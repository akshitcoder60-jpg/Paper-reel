"""One render job. A thread runs it on desktop, a foreground service on Android."""
import json, os, shutil, time

import engine


class FileStop:
    def __init__(self, path):
        self.path = path

    def is_set(self):
        return os.path.exists(self.path)


def save_status(folder, **status):
    path = os.path.join(folder, "status.json")
    status["time"] = time.time()
    with open(path + ".part", "w") as f:
        json.dump(status, f)
    os.replace(path + ".part", path)


def job(folder, topics, minutes, quality, voice, music, theme, files, nonstop=False):
    """Makes one video per line. Non-stop mode then carries on with related topics."""
    stop = FileStop(os.path.join(folder, "stop"))
    queue = [t.strip() for t in topics.splitlines() if t.strip()] or [""]
    typed, done, i, failures, note = len(queue), [], 0, 0, ""

    def report(f, m):
        total = "" if nonstop else f" of {len(queue)}"
        save_status(folder, state="running", f=f, m=f"Video {i + 1}{total}: {m}", videos=done)

    try:
        while i < len(queue) and failures < 3:
            if stop.is_set():
                raise engine.Stopped
            if shutil.disk_usage(folder).free < 2e9:
                note = " Stopped because less than 2 GB of storage is free."
                break
            try:
                done.append(engine.make_video(
                    queue[i], minutes, folder, quality=quality, voice=voice, music=music,
                    theme=theme, files=files if i < typed else [], report=report, stop=stop))
                failures = 0
                if nonstop and i == len(queue) - 1 and queue[i]:
                    seen = {q.lower() for q in queue}
                    queue += [q for q in engine.follow_ups(queue[i]) if q.lower() not in seen]
            except engine.Stopped:
                raise
            except Exception as e:
                failures += 1
                note = f" Last problem: {e}"
            i += 1
        if done:
            where = os.path.dirname(done[-1])
            save_status(folder, state="done", f=1, videos=done, path=done[-1],
                        m=f"{len(done)} video(s) saved in {where}.{note}")
        else:
            save_status(folder, state="error", f=0, m=f"Couldn't finish.{note}")
    except engine.Stopped:
        save_status(folder, state="stopped", f=0, videos=done, path=done[-1] if done else "",
                    m=f"Stopped after {len(done)} video(s). Use the same settings to resume.")


if __name__ == "__main__":      # Android service process
    from jnius import autoclass
    service = autoclass("org.kivy.android.PythonService").mService
    service.setAutoRestartService(False)
    Context = autoclass("android.content.Context")
    PowerManager = autoclass("android.os.PowerManager")
    lock = service.getSystemService(Context.POWER_SERVICE).newWakeLock(
        PowerManager.PARTIAL_WAKE_LOCK, "paperreel:render")
    lock.acquire()              # keeps the CPU working with the screen off
    try:
        job(**json.loads(os.environ["PYTHON_SERVICE_ARGUMENT"]))
    finally:
        lock.release()
        service.stopSelf()
