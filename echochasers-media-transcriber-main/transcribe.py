import whisper
import subprocess
import os
from flask import Flask, render_template, request, send_from_directory, jsonify
import warnings
import langcodes
from googletrans import Translator

warnings.filterwarnings("ignore", message="FP16 is not supported on CPU; using FP32 instead")

app = Flask(__name__)
UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {'mp4', 'mp3', 'wav'}

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def convert_to_wav(input_file, output_file):
    command = [
        'ffmpeg', '-i', input_file, '-vn',
        '-acodec', 'pcm_s16le', '-ar', '44100', '-ac', '2', output_file
    ]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def transcribe_audio(audio_path):
    model = whisper.load_model("small")
    return model.transcribe(audio_path, verbose=False)

def format_timestamp(seconds):
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds - int(seconds)) * 1000)
    return f"{hours:02}:{minutes:02}:{secs:02},{millis:03}"

def generate_srt(segments, path):
    with open(path, 'w', encoding='utf-8') as f:
        for i, seg in enumerate(segments, 1):
            start = format_timestamp(seg['start'])
            end = format_timestamp(seg['end'])
            text = seg['text'].strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")

@app.route('/')
def index():
    if os.path.exists(UPLOAD_FOLDER):
        for filename in os.listdir(UPLOAD_FOLDER):
            try:
                os.remove(os.path.join(UPLOAD_FOLDER, filename))
            except:
                pass
    return render_template('index.html')

@app.route('/upload', methods=['POST'])
def upload_file():
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    file = request.files.get('file')
    if not file or file.filename == '':
        return "No file selected"
    if not allowed_file(file.filename):
        return "Unsupported file type"

    filename = file.filename
    input_path = os.path.join(UPLOAD_FOLDER, filename)
    file.save(input_path)

    base = os.path.splitext(filename)[0]
    wav_path = os.path.join(UPLOAD_FOLDER, base + '.wav')
    txt_path = os.path.join(UPLOAD_FOLDER, base + '.txt')
    srt_path = os.path.join(UPLOAD_FOLDER, base + '.srt')

    convert_to_wav(input_path, wav_path)
    result = transcribe_audio(wav_path)
    transcription = result["text"]
    segments = result["segments"]
    lang_code = result.get("language", "unknown")
    lang_name = langcodes.Language.make(lang_code).language_name().capitalize()

    with open(txt_path, 'w', encoding='utf-8') as f:
        f.write(transcription)
    generate_srt(segments, srt_path)

    return render_template(
        'result.html',
        transcription=transcription,
        segments=segments,
        language=lang_name,
        txt_file=os.path.basename(txt_path),
        srt_file=os.path.basename(srt_path),
        wav_file=os.path.basename(wav_path)
    )

@app.route('/uploads/<filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename, as_attachment=True)

@app.route('/translate', methods=['POST'])
def translate_text():
    data = request.get_json()
    text = data['text']
    lang = data['lang']
    segments = data.get('segments', [])

    translator = Translator()
    translated_text = translator.translate(text, dest=lang).text
    lang_name = langcodes.Language.make(lang).language_name().capitalize()

    texts = [seg['text'] for seg in segments]
    try:
        translations = translator.translate(texts, dest=lang)
    except:
        translations = []

    translated_segments = []
    for i, seg in enumerate(segments):
        translated_text_seg = translations[i].text if i < len(translations) else seg['text']
        translated_segments.append({
            "start": seg["start"],
            "end": seg["end"],
            "text": translated_text_seg
        })

    return jsonify({
        "translated": translated_text,
        "lang_name": lang_name,
        "segments": translated_segments
    })

if __name__ == '__main__':
    app.run(debug=True)
