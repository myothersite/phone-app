from flask import Flask, request, jsonify, send_from_directory
from flask_cors import CORS
import hashlib, json, os, base64
from Crypto.Cipher import AES
from datetime import datetime
import traceback
import threading
import time
from waitress import serve
import binascii

app = Flask(__name__)
CORS(app)

PASSWORD_QPYTHON = "Password"  # shared with QPython
PASSWORD_FRONTEND = "PasswordFrontEnd"   # shared with CryptoJS frontend
DATA_PATH = "data/log.json"
STATIC_PATH = "static/latest.json"

os.makedirs("data", exist_ok=True)
os.makedirs("static", exist_ok=True)

# === Manual padding ===
def universal_unpad(data: bytes) -> bytes:
    # First, remove all trailing '*' and valid PKCS#7 bytes (1–16)
    while data and (data[-1] == ord('*') or 1 <= data[-1] <= 16):
        last = data[-1]
        if last == ord('*'):
            data = data[:-1]
        elif data.endswith(bytes([last]) * last):
            data = data[:-last]
        else:
            break
    return data

def derive_key(pw):
    return hashlib.sha256(pw.encode()).digest()[:16]

def decrypt_from_qpython(raw_data, password):
    raw = raw_data
    iv = raw[:16]
    ciphertext = raw[16:]
    key = derive_key(password)
    cipher = AES.new(key, AES.MODE_CBC, iv)
    padded = cipher.decrypt(ciphertext)
    return universal_unpad(padded).decode()

def evp_bytes_to_key(password, salt, key_len=32, iv_len=16):
    dtot = b""
    d = b""
    while len(dtot) < key_len + iv_len:
        d = hashlib.md5(d + password + salt).digest()
        dtot += d
    return dtot[:key_len], dtot[key_len:key_len+iv_len]

def encrypt_for_frontend(plaintext, password):
    password_bytes = password.encode('utf-8')
    salt = os.urandom(8)
    key, iv = evp_bytes_to_key(password_bytes, salt)

    # PKCS7 padding
    pad_len = 16 - (len(plaintext) % 16)
    padded = plaintext.encode('utf-8') + bytes([pad_len]*pad_len)

    cipher = AES.new(key, AES.MODE_CBC, iv)
    encrypted = cipher.encrypt(padded)
    openssl_bytes = b"Salted__" + salt + encrypted
    return base64.b64encode(openssl_bytes).decode('utf-8')

@app.route('/api', methods=['POST'])
def receive():
    try:
        data = request.json.get("data", "")
        print("Getting request")
        data=binascii.unhexlify(data)
        print(str(data))
        decrypted = decrypt_from_qpython(data, PASSWORD_QPYTHON)
        parsed = json.loads(decrypted)

        timestamp = datetime.utcnow().strftime("%Y%m%d%H%M%S")

        # Load existing log
        log = {}
        if os.path.exists(DATA_PATH):
            with open(DATA_PATH, 'r') as f:
                log = json.load(f)

        log[timestamp] = parsed

        with open(DATA_PATH, 'w') as f:
            json.dump(log, f, indent=2)

        latest_payload = {}
        # Load existing payload if it exists
        if os.path.exists(STATIC_PATH):
            with open(STATIC_PATH, 'r') as f:
                try:
                    latest_payload = json.load(f)
                except json.JSONDecodeError:
                    latest_payload = {"location":None, "image": None}

        # Only update static if image present
        latest_payload['location'] = encrypt_for_frontend(json.dumps(parsed.get("location", {})), PASSWORD_FRONTEND)
        if isinstance(parsed.get("image"), str):
            latest_payload["image"] = encrypt_for_frontend(parsed["image"], PASSWORD_FRONTEND)
        with open(STATIC_PATH, 'w') as f:
            f.write(json.dumps(latest_payload))

        return jsonify({"status": "OK"}), 200

    except Exception as e:
        traceback.print_exc()
        return jsonify({"error": str(e)}), 500

@app.route('/')
def serve_index():
    return send_from_directory(os.getcwd(), 'index.html')
# Function to start the Flask app in a separate thread
def run_flask():
    serve(app, host='0.0.0.0', port=9000, threads=1)
    #app.run(port=9000, debug=False, use_reloader=False)

if __name__ == "__main__":
    flask_thread = threading.Thread(target=run_flask)
    flask_thread.start()
