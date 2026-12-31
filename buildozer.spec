[app]
title = Paper Reel
package.name = paperreel
package.domain = org.example
source.dir = .
source.include_exts = py,ttf,txt,png
icon.filename = assets/icon.png
presplash.filename = assets/presplash.png
android.presplash_color = #14213D
version = 1.0
requirements = python3,kivy==2.3.1,pillow,numpy,pypdf,pyjnius,requests,urllib3,certifi,charset-normalizer,idna,openssl,ffmpeg,av,av_codecs,libx264,androidstorage4kivy
orientation = portrait,landscape
android.permissions = INTERNET,FOREGROUND_SERVICE,FOREGROUND_SERVICE_DATA_SYNC,WAKE_LOCK,POST_NOTIFICATIONS
services = Renderer:service.py:foreground:foregroundServiceType=dataSync
android.extra_manifest_xml = ./tts_queries.xml
p4a.branch = develop
android.api = 36
android.minapi = 29
android.archs = arm64-v8a
android.accept_sdk_license = True
android.release_artifact = aab

[buildozer]
log_level = 2
