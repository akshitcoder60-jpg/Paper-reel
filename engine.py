"""Paper Reel engine: Wikipedia -> handwritten notebook slides -> long MP4."""
import argparse, glob, hashlib, io, json, math, os, random, re, shutil, threading, time
from fractions import Fraction

import av
import wave
from concurrent.futures import ThreadPoolExecutor, as_completed
from functools import lru_cache
import brain
import device
import numpy as np
import requests
import sound
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FPS = 12                      # low frame rate keeps 200-minute renders practical
HERE = os.path.dirname(os.path.abspath(__file__))
# paper, ink, ruled lines, accent, highlighter
THEMES = {"Notebook": ("#FBFCFF", "#1B2A5B", "#BFD3EA", "#E4576B", "#FFE45C"),
          "Chalkboard": ("#20372F", "#F4F7EF", "#35524A", "#FFB4A2", "#3E7A68"),
          "Blueprint": ("#1D4E89", "#FFFFFF", "#3A6BA6", "#FFD166", "#3F7FC4"),
          "Kraft": ("#DDBC8E", "#2E1C10", "#C7A273", "#A23E48", "#F8EBCB")}
SIZES = {"720p": (1280, 720), "1080p": (1920, 1080)}

web = requests.Session()
# Wikimedia asks for a real contact here. Change it before you release.
web.headers["User-Agent"] = "PaperReel/1.0 (contact: you@example.com)"


class Stopped(Exception):
    pass


def get(url, **params):
    for attempt in range(5):
        try:
            r = web.get(url, params=params, timeout=30)
            r.raise_for_status()
            return r
        except requests.RequestException:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)


def ensure_fonts(folder):
    """Copies the bundled fonts. Any extra .ttf you drop in the folder is used too."""
    os.makedirs(folder, exist_ok=True)
    for path in glob.glob(os.path.join(HERE, "fonts", "*.ttf")):
        target = os.path.join(folder, os.path.basename(path))
        if not os.path.exists(target):
            shutil.copy(path, target)
    return sorted(glob.glob(os.path.join(folder, "*.ttf")))


# ---------- web data ----------
def api(lang, **params):
    params.update(action="query", format="json", formatversion=2)
    return get(f"https://{lang}.wikipedia.org/w/api.php", **params).json().get("query", {})


def titles(topics, lang):
    seen, offset, found = set(), 0, True
    while found:
        found = False
        for topic in topics:
            hits = api(lang, list="search", srsearch=topic, srlimit=20, sroffset=offset)
            for hit in hits.get("search", []):
                found = True
                if hit["title"] not in seen:
                    seen.add(hit["title"])
                    yield hit["title"]
        offset += 20


def chunks(text, limit=40):
    text = re.split(r"\n==+ *(?:See also|References|Notes|External links)", text)[0]
    text = re.sub(r"(?m)^=.*=$", "", text)
    buf = []
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        words = sentence.split()
        if buf and len(buf) + len(words) > limit:
            yield " ".join(buf)
            buf = []
        buf += words
        while len(buf) > limit:
            yield " ".join(buf[:limit])
            buf = buf[limit:]
    if buf:
        yield " ".join(buf)


def plan(topics, seconds, lang, job, report, stop):
    slides, total = [], 0.0
    os.makedirs(os.path.join(job, "img"), exist_ok=True)
    for title in titles(topics, lang):
        if stop.is_set():
            raise Stopped
        pages = api(lang, titles=title, prop="extracts|pageimages|info", explaintext=1,
                    piprop="thumbnail|name", pithumbsize=960, inprop="url").get("pages")
        if not pages:
            continue
        page, photo = pages[0], None
        if "thumbnail" in page:
            photo = os.path.join(job, "img", f"{page['pageid']}.png")
            try:
                raw = get(page["thumbnail"]["source"]).content
                Image.open(io.BytesIO(raw)).convert("RGB").save(photo)
            except (requests.RequestException, OSError):
                photo = None
        for text in chunks(page.get("extract", "")):
            secs = len(text.split()) / 2.6 + 1.5
            slides.append(dict(title=page["title"], text=text, photo=photo, secs=secs,
                               url=page["fullurl"], image=page.get("pageimage")))
            total += secs
            report(0.15 * min(total / seconds, 1), f"Gathering: {page['title']}")
            if total >= seconds:
                return slides
    return slides


def subject_of(question):
    return re.sub(r"(?i)^\s*(please )?(explain|what is|what are|tell me about|teach me|"
                  r"describe|how does)\s+(to me )?", "", question).strip(" ?.")


def research(question, lang):
    """Reference notes for the AI, so lessons rest on more than its memory."""
    notes, links = [], []
    try:
        for hit in api(lang, list="search", srsearch=subject_of(question), srlimit=2).get("search", []):
            page = api(lang, titles=hit["title"], prop="extracts|info", explaintext=1,
                       inprop="url")["pages"][0]
            notes.append(page.get("extract", "")[:5900])
            links.append(page["fullurl"])
    except (requests.RequestException, KeyError, IndexError, ValueError):
        pass                        # offline: the AI writes from what it knows
    return "\n".join(notes), links


def clock(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def cards(count, layout, W, k):
    """Boxes for a diagram in the right-hand column."""
    for i in range(count):
        if layout == "grid":
            x, y, w, h = W - 470 * k + i % 2 * 210 * k, (190 + i // 2 * 162) * k, 190 * k, 140 * k
        elif layout == "cycle":
            angle = 2 * math.pi * i / count
            x = W - 360 * k + math.sin(angle) * 165 * k
            y, w, h = (370 - math.cos(angle) * 170) * k, 180 * k, 68 * k
        else:
            x, y, w, h = W - 470 * k, (180 + i * 98) * k, 400 * k, 70 * k
        yield int(x), int(y), int(x + w), int(y + h)


def gather(question, files, minutes, out_dir, job, lang, report, stop):
    def check():
        if stop.is_set():
            raise Stopped

    pictures, material = [], []
    for i, path in enumerate(files):
        if path.lower().endswith(brain.PICTURES):
            pictures.append(os.path.join(job, f"picture_{i}.png"))
            Image.open(path).convert("RGB").save(pictures[-1])
        else:
            material.append(brain.read(path))
    material = "\n".join(material).strip()
    model = brain.find_model()
    if model and (question or material):
        links, source = [], "Script written by a local AI. Check important facts."
        if not material:
            material, links = research(question, lang)
            if links:
                source = "Written by a local AI using Wikipedia (CC BY-SA 4.0). Check facts."
        scenes = brain.lesson(question, material, minutes, model, report, check)
        agenda = dict(title=(subject_of(question) or "Today's lesson").capitalize()[:60],
                      say="Here is what we will cover.", layout="flow",
                      points=[x["title"] for x in scenes[:5]])
        slides = [dict(title=x["title"], text=x["say"], points=x.get("points"),
                       layout=x.get("layout"), source=source, url=links[0] if links else "",
                       secs=len(x["say"].split()) / 2.7 + 1) for x in [agenda, *scenes]]
    elif material:
        slides, total = [], 0
        for text in chunks(material):
            slides.append(dict(title=question or "From your file", text=text,
                               source="Source: your attachment", secs=len(text.split()) / 2.6 + 1.5))
            total += slides[-1]["secs"]
    else:
        topic = subject_of(question)
        topics = [t.strip(" ?.") for t in topic.split(",") if t.strip(" ?.")]
        if not topics:
            raise ValueError("Type a question, or attach a document")
        slides = plan(topics, minutes * 60, lang, job, report, stop)
    for i, s in enumerate(slides):
        s.setdefault("url", "")
        s.setdefault("image", None)
        s.setdefault("photo", None)
        if pictures and i % 3 == 0:
            s["photo"], s["points"] = pictures[i // 3 % len(pictures)], None
    return slides


def follow_ups(topic, lang="en"):
    """Next questions for non-stop mode."""
    model = brain.find_model()
    if model:
        return brain.ask(model, f"Suggest 5 follow-up lesson questions after: {topic}", brain.TEXT)
    return [h["title"] for h in api(lang, list="search", srsearch=topic, srlimit=10).get("search", [])]


# ---------- image engine ----------
def wrap(text, font, width):
    lines, line = [], ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and font.getlength(trial) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    return lines + [line]


def fit(text, path, size, width, height):
    while True:
        font = ImageFont.truetype(path, size)
        lines = wrap(text, font, width)
        fits = len(lines) * size * 1.35 <= height and all(font.getlength(x) <= width for x in lines)
        if fits or size <= 14:
            return font, lines, int(size * 1.35)
        size -= 2


@lru_cache(maxsize=8)
def background(size, paper):
    grain = Image.effect_noise(size, 20).convert("RGB")
    return Image.blend(Image.new("RGB", size, paper), grain, 0.06)


def render(slide, font_path, size, theme="Auto mix"):
    """Returns (blank page, finished page, boxes to reveal in writing order)."""
    W, H = size
    k = H / 720
    if theme not in THEMES:
        theme = list(THEMES)[int(hashlib.md5(slide["title"].encode()).hexdigest(), 16) % len(THEMES)]
    paper, ink, rule, accent, mark = THEMES[theme]
    rng = random.Random(slide["text"])
    base = background(size, paper).copy()
    d = ImageDraw.Draw(base)
    thin = max(1, int(k))
    for y in range(int(160 * k), H, int(48 * k)):
        d.line([(0, y), (W, y)], fill=rule, width=thin)
    if theme == "Blueprint":
        for x in range(0, W, int(48 * k)):
            d.line([(x, 0), (x, H)], fill=rule, width=thin)
    d.line([(80 * k, 0), (80 * k, H)], fill=accent, width=int(3 * k))
    for _ in range(8):          # hand-drawn stars in the margins
        x = rng.choice([rng.uniform(20, 62) * k, W - rng.uniform(16, 36) * k])
        y, r = rng.uniform(30, 690) * k, rng.uniform(8, 15) * k
        points = [(x + math.sin(i * math.pi / 5) * r * (1 if i % 2 == 0 else .45),
                   y - math.cos(i * math.pi / 5) * r * (1 if i % 2 == 0 else .45))
                  for i in range(11)]
        d.line(points, fill=accent, width=max(2, int(2 * k)), joint="curve")
    points = [str(p) for p in (slide.get("points") or [])][:5]
    width = W - (640 if points else 220) * k
    if slide["photo"] and not points:
        width = W - 640 * k
        pic = Image.open(slide["photo"]).convert("RGB")
        pic.thumbnail((int(400 * k), int(400 * k)))
        card = Image.new("RGBA", (pic.width + int(28 * k), pic.height + int(70 * k)), "#FFFDF8")
        card.paste(pic, (int(14 * k), int(14 * k)))
        ImageDraw.Draw(card).rectangle(
            [card.width / 2 - 60 * k, 0, card.width / 2 + 60 * k, 24 * k], fill=accent)
        card = card.rotate(rng.uniform(-4, 4), expand=True, resample=Image.BICUBIC)
        pad = int(30 * k)
        layer = Image.new("RGBA", (card.width + 2 * pad, card.height + 2 * pad))
        layer.paste((0, 0, 0, 100), (pad + int(8 * k), pad + int(12 * k)), card.split()[3])
        layer = layer.filter(ImageFilter.GaussianBlur(10 * k))
        layer.alpha_composite(card, (pad, pad))
        base.paste(layer, (int(W - card.width - 45 * k) - pad, int(180 * k) - pad), layer)
    full, boxes = base.copy(), []
    d = ImageDraw.Draw(full)

    def write(text, top, pt, height, title=False):
        font, lines, step = fit(text, font_path, int(pt * k), width, height)
        for i, line in enumerate(lines):
            xy = (110 * k, top + i * step)
            box = [int(v) for v in d.textbbox(xy, line, font=font)]
            if title:
                d.rectangle([box[0] - 6, (box[1] + box[3]) // 2, box[2] + 6, box[3] + 4], fill=mark)
                box = [box[0] - 6, box[1], box[2] + 6, box[3] + 5]
            d.text(xy, line, font=font, fill=ink)
            boxes.append(box)
        if title:               # wavy underline
            x0, x1, y = boxes[-1][0], boxes[-1][2], boxes[-1][3] + int(8 * k)
            d.line([(x, y + math.sin(x / (14 * k)) * 4 * k) for x in range(x0, x1, 4)],
                   fill=accent, width=max(2, int(3 * k)))
            boxes.append([x0, y - int(8 * k), x1, y + int(8 * k)])

    write(slide["title"], 30 * k, 64, 115 * k, title=True)
    write(slide["text"], 190 * k, 46, 450 * k)
    layout = slide.get("layout")
    places = list(cards(len(points), layout, W, k))
    if layout == "cycle" and places:
        ring = [int(W - 435 * k), int(234 * k), int(W - 105 * k), int(574 * k)]
        d.ellipse(ring, outline=accent, width=max(2, int(4 * k)))
        boxes.append(ring)
    for i, (point, (x0, y0, x1, y1)) in enumerate(zip(points, places)):
        d.rounded_rectangle([x0, y0, x1, y1], int(22 * k), fill=mark, outline=accent,
                            width=max(2, int(4 * k)))
        font, lines, _ = fit(point, font_path, int(36 * k), x1 - x0 - 24 * k, y1 - y0 - 10 * k)
        d.multiline_text(((x0 + x1) // 2, (y0 + y1) // 2), "\n".join(lines), font=font,
                         fill=ink, anchor="mm", align="center")
        bottom = y1 + 1
        if layout not in ("cycle", "grid") and i < len(points) - 1:
            middle, bottom = (x0 + x1) // 2, int(y0 + 98 * k)
            d.line([(middle, y1), (middle, bottom)], fill=accent, width=max(2, int(4 * k)))
        boxes.append([x0, y0, x1 + 1, bottom])
    d.text((110 * k, H - 40 * k), slide.get("source", "Text: Wikipedia, CC BY-SA 4.0"),
           font=ImageFont.truetype(font_path, int(22 * k)), fill=ink)
    return base, full, boxes


def planes(image):
    return av.VideoFrame.from_image(image).reformat(format="yuv420p").to_ndarray()


def reveal(base, full, boxes, steps):
    """Writing animation, composed straight in the video's own YUV format."""
    W, H = base.size
    frame, ink = planes(base), planes(full)

    def views(a):
        return (a[:H], a[H:H + H // 4].reshape(H // 2, W // 2),
                a[H + H // 4:].reshape(H // 2, W // 2))

    total = sum(b[2] - b[0] for b in boxes)
    for i in range(steps):
        left = total * (i + 1) / steps
        for x0, y0, x1, y1 in boxes:
            take = int(min(x1 - x0, left))
            if take <= 0:
                break
            left -= take
            xa, ya = max(0, x0) & ~1, max(0, y0) & ~1
            xb, yb = min(W, x0 + take + 1) & ~1, min(H, y1 + 1) & ~1
            for n, (to, source) in enumerate(zip(views(frame), views(ink))):
                d = 2 if n else 1
                to[ya // d:yb // d, xa // d:xb // d] = source[ya // d:yb // d, xa // d:xb // d]
        yield frame


# ---------- video engine ----------
def codec():
    for name in ("libx264", "mpeg4"):
        try:
            av.codec.Codec(name, "w")
            return name
        except Exception:
            pass
    raise RuntimeError("This FFmpeg build has no usable video encoder")


def encode(path, size, pages, stop):
    """pages yields (blank, full, boxes, seconds). Writes one resumable segment."""
    name, n, track, lengths = codec(), 0, [], []
    with av.open(path + ".part", "w", format="mp4") as out:
        stream = out.add_stream(name, rate=FPS)
        stream.width, stream.height, stream.pix_fmt = *size, "yuv420p"
        if name == "libx264":
            stream.options = {"preset": "superfast", "crf": "23", "tune": "stillimage", "bf": "0"}
        else:
            stream.bit_rate = 3_000_000
        for base, full, boxes, secs, speech in pages:
            total = max(int(secs * FPS), math.ceil((len(speech) / sound.SR + 0.8) * FPS))
            pcm = np.zeros(total * sound.SR // FPS, np.int16)
            pcm[:len(speech)] = speech
            track.append(pcm)
            lengths.append(total / FPS)
            steps = int(min(2.5, secs / 3) * FPS)
            def timeline():
                yield from ((f, 2) for f in reveal(base, full, boxes, steps // 2))
                yield planes(full), total - 2 * (steps // 2)
            for image, count in timeline():
                if stop.is_set():
                    raise Stopped
                frame = av.VideoFrame.from_ndarray(image, format="yuv420p")
                frame.time_base = Fraction(1, FPS)
                ticks = list(range(0, count, FPS * 5))  # a still page needs very few frames
                if count > 2 and ticks[-1] != count - 1:
                    ticks.append(count - 1)
                for tick in ticks:
                    frame.pts = n + tick
                    out.mux(stream.encode(frame))
                n += count
        out.mux(stream.encode())
    sound.save(path[:-4] + ".wav", np.concatenate(track))
    with open(path[:-4] + ".len", "w") as f:
        json.dump(lengths, f)
    os.replace(path + ".part", path)


def join(parts, dest, bed):
    """Stitches segments without re-encoding."""
    with av.open(dest + ".part", "w", format="mp4") as out:
        target, offset = None, 0
        for part in parts:
            with av.open(part) as inp:
                source = inp.streams.video[0]
                if target is None:
                    if hasattr(out, "add_stream_from_template"):
                        target = out.add_stream_from_template(source)
                    else:
                        target = out.add_stream(template=source)
                    track = sound.Soundtrack(out, bed)
                for packet in inp.demux(source):
                    if packet.dts is None:
                        continue
                    packet.pts += offset
                    packet.dts += offset
                    packet.stream = target
                    out.mux(packet)
                with wave.open(part[:-4] + ".wav") as w:     # exact length of this part
                    offset += round(Fraction(w.getnframes(), sound.SR) / source.time_base)
            track.add(part[:-4] + ".wav")
        track.close()
    os.replace(dest + ".part", dest)


def make_video(topics, minutes, out_dir, lang="en", quality="720p",
               report=lambda f, m: None, stop=None, png=False, voice=True, music=True, theme="Auto mix", files=()):
    stop = stop or threading.Event()
    topics = topics.strip()
    if not topics and not files:
        raise ValueError("Type a question, or attach a document")
    minutes = max(2, min(200, int(minutes)))
    size = SIZES[quality]
    key = hashlib.sha1(json.dumps([topics, minutes, lang, quality, voice, music, theme, list(files),
                                   brain.find_model(), 5]).encode()).hexdigest()[:10]
    job = os.path.join(out_dir, "job_" + key)
    os.makedirs(job, exist_ok=True)
    videos = os.path.join(out_dir, "videos")
    os.makedirs(videos, exist_ok=True)
    slug = re.sub(r"\W+", "_", topics).strip("_")[:40] or "lesson"
    final, plan_file = os.path.join(videos, f"{slug}_{key}.mp4"), os.path.join(job, "plan.json")
    if os.path.exists(final):
        return final
    fonts = ensure_fonts(os.path.join(out_dir, "fonts"))
    if os.path.exists(plan_file):
        with open(plan_file, encoding="utf-8") as f:
            slides = json.load(f)
    else:
        slides = gather(topics, files, minutes, out_dir, job, lang, report, stop)
        if not slides:
            raise ValueError("No articles found. Try broader topics")
        with open(plan_file + ".part", "w", encoding="utf-8") as f:
            json.dump(slides, f)
        os.replace(plan_file + ".part", plan_file)

    def font_for(title):
        return fonts[int(hashlib.md5(title.encode()).hexdigest(), 16) % len(fonts)]

    def pages(batch, first):
        speech = [sound.SILENT] * len(batch)
        if voice:
            folder = os.path.join(job, f"say_{first}")    # one per worker
            os.makedirs(folder, exist_ok=True)
            speech = sound.narrate([s["text"] for s in batch], folder)
            shutil.rmtree(folder, ignore_errors=True)
        for i, s in enumerate(batch, first):
            base, full, boxes = render(s, font_for(s["title"]), size, theme)
            for image in (base, full):
                ImageDraw.Draw(image).rectangle(
                    [0, size[1] - 7, size[0] * (i + 1) / len(slides), size[1]], fill="#FF6B6B")
            if i == 0:
                full.save(os.path.join(job, "thumbnail.png"))
            if png:
                full.save(os.path.join(job, f"slide_{i:05}.png"))
            yield base, full, boxes, s["secs"], speech[i - first]

    starts = range(0, len(slides), 10)
    parts = [os.path.join(job, f"seg_{i:05}.mp4") for i in starts]
    workers = device.WORKERS
    report(0.15, f"Rendering {len(slides)} slides")
    with ThreadPoolExecutor(workers) as pool:
        tasks = [pool.submit(encode, part, size, pages(slides[i:i + 10], i), stop)
                 for i, part in zip(starts, parts) if not os.path.exists(part)]
        try:
            for done, task in enumerate(as_completed(tasks), 1):
                task.result()
                report(0.15 + 0.8 * done / len(tasks), f"Rendered part {done} of {len(tasks)}")
        except BaseException:
            pool.shutdown(cancel_futures=True)
            raise

    names = list(dict.fromkeys(s["title"] for s in slides))
    credits = [dict(title="Sources", text=", ".join(names[i:i + 12]), photo=None,
                    source=slides[0].get("source", "Text: Wikipedia, CC BY-SA 4.0"))
               for i in range(0, len(names), 12)]
    parts.append(os.path.join(job, "credits.mp4"))
    encode(parts[-1], size, ((*render(c, fonts[0], size, theme), 6, sound.SILENT) for c in credits), stop)
    with open(os.path.join(job, "credits.txt"), "w", encoding="utf-8") as f:
        for url, image in dict.fromkeys((s["url"], s["image"]) for s in slides):
            f.write(f"{url}\n")
            if image:
                f.write(f"  image: https://commons.wikimedia.org/wiki/File:{image.replace(' ', '_')}\n")
    report(0.97, "Joining segments")
    join(parts, final, sound.music_bed(out_dir) if music else None)
    lengths, start = [], 0
    for part in parts[:-1]:
        with open(part[:-4] + ".len") as f:
            lengths += json.load(f)
    with open(final[:-4] + ".srt", "w", encoding="utf-8") as f:
        for number, (slide, secs) in enumerate(zip(slides, lengths), 1):
            f.write(f"{number}\n{clock(start)} --> {clock(start + secs)}\n{slide['text']}\n\n")
            start += secs
    for part in parts:
        os.remove(part)
        os.remove(part[:-4] + ".len")
        os.remove(part[:-4] + ".wav")
    report(1, "Video ready")
    return final


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("topics")
    p.add_argument("--minutes", type=int, default=20)
    p.add_argument("--quality", choices=SIZES, default="720p")
    p.add_argument("--lang", default="en")
    p.add_argument("--png", action="store_true", help="also save every slide as an image")
    p.add_argument("--no-voice", action="store_true")
    p.add_argument("--no-music", action="store_true")
    p.add_argument("--files", nargs="*", default=[])
    a = p.parse_args()
    print(make_video(a.topics, a.minutes, "output", a.lang, a.quality,
                     lambda f, m: print(f"{f:6.1%} {m}"), png=a.png,
                     files=a.files, voice=not a.no_voice, music=not a.no_music))
