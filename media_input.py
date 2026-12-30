"""Bounded media decoding for explicitly authorised Telegram test chats."""
import asyncio
import base64
import io
import math
import shutil
import struct
import subprocess
import tempfile
import wave
import zlib
from pathlib import Path

MAX_FILE = 18 * 1024 * 1024
MAX_VOICE_SECONDS = 180
MAX_VIDEO_SECONDS = 65

class MediaUnavailable(Exception):
    pass

def media_kind(message):
    if getattr(message, "photo", None):
        return "photo"
    if getattr(message, "voice", None):
        return "voice"
    if getattr(message, "video_note", None):
        return "video_note"
    if getattr(message,"animation",None):
        return "animation"
    if getattr(message,"sticker",None):
        return "sticker"
    return None

def media_label(kind):
    return {"photo":"фотографию", "voice":"голосовое сообщение", "video_note":"видеокружок","animation":"GIF-анимацию","sticker":"стикер"}[kind]

def data_url(mime, data):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")

def picture(data):
    if data.startswith(b"\xff\xd8"):
        mime = "image/jpeg"
    elif data.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "image/png"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        raise MediaUnavailable("unsupported image")
    return {"type":"input_image", "image_url":data_url(mime,data),"detail":"auto"}

def sound(data, mime):
    return {"type":"input_audio","audio_url":data_url(mime,data)}

def ffmpeg_executable():
    candidate = shutil.which("ffmpeg")
    if candidate:
        return candidate
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()

def decode_video(data, duration):
    ffmpeg=ffmpeg_executable()
    duration=max(0.1,min(float(duration),MAX_VIDEO_SECONDS))
    parts=[]
    with tempfile.TemporaryDirectory(prefix="telegram-media-") as directory:
        path=Path(directory)/"clip.mp4"
        path.write_bytes(data)
        # Uniform sampling, not continuous video: do not infer unseen events.
        times=[min(duration*ratio,max(0,duration-0.1)) for ratio in (0.08,0.28,0.5,0.72,0.92)]
        for position in times:
            out=subprocess.run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error",
                "-protocol_whitelist","file,pipe","-ss",f"{position:.3f}","-i",str(path),
                "-frames:v","1","-vf","scale=640:640:force_original_aspect_ratio=decrease",
                "-f","image2pipe","-vcodec","mjpeg","-q:v","4","pipe:1"],
                capture_output=True,timeout=12,check=False)
            if out.returncode==0 and out.stdout:
                parts.append(picture(out.stdout))
        if not parts:
            raise MediaUnavailable("no video frames")
        audio=subprocess.run([ffmpeg,"-nostdin","-hide_banner","-loglevel","error",
            "-protocol_whitelist","file,pipe","-i",str(path),"-t",str(MAX_VIDEO_SECONDS),
            "-vn","-ac","1","-ar","16000","-codec:a","libmp3lame","-b:a","48k",
            "-f","mp3","pipe:1"],capture_output=True,timeout=15,check=False)
        if audio.returncode==0 and audio.stdout:
            parts.append(sound(audio.stdout,"audio/mpeg"))
    return parts

async def fetch_media(message,bot,kind):
    media=message.photo[-1] if kind=="photo" else getattr(message,kind)
    if kind=="sticker" and getattr(media,"is_animated",False):
        return [] # Telegram TGS sticker: use associated emoji, do not claim to have viewed it.
    if getattr(media,"file_size",0) and media.file_size>MAX_FILE:
        raise MediaUnavailable("file too large")
    duration=getattr(media,"duration",0)
    if kind=="voice" and (duration>MAX_VOICE_SECONDS or duration<=0):
        raise MediaUnavailable("voice duration")
    if kind in ("video_note","animation") and (duration>MAX_VIDEO_SECONDS or duration<=0):
        raise MediaUnavailable("video duration")
    f=await bot.get_file(media.file_id)
    if getattr(f,"file_size",0) and f.file_size>MAX_FILE:
        raise MediaUnavailable("file too large")
    data=bytes(await f.download_as_bytearray())
    if not data or len(data)>MAX_FILE:
        raise MediaUnavailable("invalid file length")
    if kind=="photo" or (kind=="sticker" and not getattr(media,"is_video",False)):
        return [picture(data)]
    if kind=="sticker":
        return await asyncio.to_thread(decode_video,data,2.5)
    if kind=="voice":
        if not data.startswith(b"OggS"):
            raise MediaUnavailable("unsupported voice format")
        return [sound(data,"audio/ogg")]
    return await asyncio.to_thread(decode_video,data,duration)

def synthetic_inputs():
    # Synthetic red square and short pure test tone, not user data.
    def chunk(t,x):
        return struct.pack(">I",len(x))+t+x+struct.pack(">I",zlib.crc32(t+x)&0xffffffff)
    n=64
    png=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">2I5B",n,n,8,2,0,0,0))
    png+=chunk(b"IDAT",zlib.compress((b"\x00"+b"\xff\x00\x00"*n)*n))+chunk(b"IEND",b"")
    dest=io.BytesIO()
    with wave.open(dest,"wb") as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000)
        w.writeframes(b"".join(struct.pack("<h",int(9000*math.sin(2*math.pi*660*i/16000))) for i in range(8000)))
    return [picture(png),sound(dest.getvalue(),"audio/wav")]
