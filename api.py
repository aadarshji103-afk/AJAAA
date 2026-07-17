from flask import Flask, request, jsonify
import requests
import sqlite3
import datetime
import secrets
import os
import json
from functools import wraps

app = Flask(__name__)

DB_PATH = os.path.join(os.path.dirname(__file__), 'keys.db')

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    
    c.execute('''CREATE TABLE IF NOT EXISTS keys (
        key TEXT PRIMARY KEY,
        device_limit INTEGER,
        request_limit INTEGER,
        days INTEGER,
        created_at TEXT,
        expires_at TEXT,
        status TEXT DEFAULT 'active'
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS devices (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT,
        device_id TEXT,
        first_used TEXT,
        FOREIGN KEY(key) REFERENCES keys(key)
    )''')
    
    c.execute('''CREATE TABLE IF NOT EXISTS requests (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT,
        request_time TEXT,
        FOREIGN KEY(key) REFERENCES keys(key)
    )''')
    
    conn.commit()
    conn.close()

init_db()

MAINTENANCE = False

def maintenance_check(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if MAINTENANCE:
            return jsonify({
                "error": "API is under maintenance. Please wait for some time.",
                "developer": "@ImmortalDady"
            }), 503
        return f(*args, **kwargs)
    return decorated

def validate_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        key = request.args.get('key')
        
        if not key:
            return jsonify({
                "error": "API key required. Use ?key=YOUR_KEY",
                "example": "/Numinfo?number=9876543210&key=YOUR_KEY",
                "developer": "@ImmortalDady"
            }), 401
        
        conn = get_db()
        c = conn.cursor()
        
        c.execute("SELECT * FROM keys WHERE key=?", (key,))
        result = c.fetchone()
        
        if not result:
            conn.close()
            return jsonify({
                "error": "Invalid API key",
                "developer": "@ImmortalDady"
            }), 401
        
        key_data = dict(result)
        
        if key_data['status'] == 'revoked':
            conn.close()
            return jsonify({
                "error": "This key has been revoked",
                "developer": "@ImmortalDady"
            }), 401
        
        if datetime.datetime.now() > datetime.datetime.fromisoformat(key_data['expires_at']):
            c.execute("UPDATE keys SET status='expired' WHERE key=?", (key,))
            conn.commit()
            conn.close()
            return jsonify({
                "error": "API key has expired",
                "developer": "@ImmortalDady"
            }), 401
        
        c.execute("SELECT COUNT(*) as count FROM devices WHERE key=?", (key,))
        device_count = c.fetchone()['count']
        
        if device_count >= key_data['device_limit']:
            conn.close()
            return jsonify({
                "error": f"Device limit reached. Maximum {key_data['device_limit']} devices allowed.",
                "developer": "@ImmortalDady"
            }), 403
        
        c.execute("SELECT COUNT(*) as count FROM requests WHERE key=?", (key,))
        request_count = c.fetchone()['count']
        
        if request_count >= key_data['request_limit']:
            conn.close()
            return jsonify({
                "error": f"Request limit reached. Maximum {key_data['request_limit']} requests allowed.",
                "developer": "@ImmortalDady"
            }), 403
        
        device_id = request.headers.get('X-Device-ID', request.remote_addr)
        
        c.execute("SELECT * FROM devices WHERE key=? AND device_id=?", (key, device_id))
        if not c.fetchone():
            c.execute("INSERT INTO devices (key, device_id, first_used) VALUES (?, ?, ?)", 
                     (key, device_id, datetime.datetime.now().isoformat()))
            conn.commit()
        
        c.execute("INSERT INTO requests (key, request_time) VALUES (?, ?)", 
                 (key, datetime.datetime.now().isoformat()))
        conn.commit()
        
        c.execute("SELECT COUNT(*) as count FROM devices WHERE key=?", (key,))
        current_devices = c.fetchone()['count']
        c.execute("SELECT COUNT(*) as count FROM requests WHERE key=?", (key,))
        current_requests = c.fetchone()['count']
        
        conn.close()
        
        request.key_info = {
            'key': key,
            'device_left': key_data['device_limit'] - current_devices,
            'request_left': key_data['request_limit'] - current_requests,
            'device_limit': key_data['device_limit'],
            'request_limit': key_data['request_limit']
        }
        
        return f(*args, **kwargs)
    return decorated

@app.route('/', methods=['GET'])
def home():
    return jsonify({
        "API": "Number Information API",
        "Description": "Get details about any mobile number using this API",
        "Endpoint": "/Numinfo?number=10_DIGIT&key=YOUR_KEY",
        "Example": "/Numinfo?number=8291391414&key=YOUR_KEY",
        "Developer": "@ImmortalDady"
    })

@app.route('/Numinfo', methods=['GET'])
@maintenance_check
@validate_key
def numinfo():
    try:
        number = request.args.get('number')
        
        if not number or len(number) != 10 or not number.isdigit():
            return jsonify({
                "error": "Invalid number. Provide 10-digit mobile number",
                "example": "/Numinfo?number=8291391414&key=YOUR_KEY",
                "developer": "@ImmortalDady"
            }), 400
        
        url = f"http://freeapistorebot.pxxl.run/pub/rajfflive/api?num={number}&key=RAJFFLIVE"
        headers = {
            'User-Agent': 'Mozilla/5.0',
            'Accept': 'application/json'
        }
        
        response = requests.get(url, headers=headers, timeout=15)
        
        if response.status_code != 200:
            return jsonify({
                "error": "Source API error",
                "status": response.status_code,
                "developer": "@ImmortalDady"
            }), 502
        
        data = response.json()
        
        keys_to_remove = ["🤖 Bot", "👨‍💻 Dev", "Bot", "Dev"]
        for k in keys_to_remove:
            if k in data:
                del data[k]
        
        data["Request Left"] = request.key_info['request_left']
        data["Device Left"] = request.key_info['device_left']
        data["Developer"] = "@ImmortalDady"
        
        return jsonify(data)
        
    except requests.exceptions.Timeout:
        return jsonify({
            "error": "Source API timeout",
            "developer": "@ImmortalDady"
        }), 504
    except Exception as e:
        return jsonify({
            "error": str(e),
            "developer": "@ImmortalDady"
        }), 500

def generate_key():
    return secrets.token_hex(16)

def create_key(device_limit, request_limit, days):
    conn = get_db()
    c = conn.cursor()
    
    key = generate_key()
    created_at = datetime.datetime.now().isoformat()
    expires_at = (datetime.datetime.now() + datetime.timedelta(days=days)).isoformat()
    
    c.execute("INSERT INTO keys (key, device_limit, request_limit, days, created_at, expires_at, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
             (key, device_limit, request_limit, days, created_at, expires_at, 'active'))
    conn.commit()
    conn.close()
    return key

def revoke_key(key):
    conn = get_db()
    c = conn.cursor()
    c.execute("UPDATE keys SET status='revoked' WHERE key=?", (key,))
    conn.commit()
    affected = c.rowcount
    conn.close()
    return affected > 0

def get_keys_list():
    conn = get_db()
    c = conn.cursor()
    c.execute("SELECT key, device_limit, request_limit, days, created_at, expires_at, status FROM keys")
    keys = c.fetchall()
    conn.close()
    
    result = []
    for k in keys:
        result.append({
            "key": k[0],
            "device_limit": k[1],
            "request_limit": k[2],
            "days": k[3],
            "created_at": k[4],
            "expires_at": k[5],
            "status": k[6]
        })
    return result

def set_maintenance(status):
    global MAINTENANCE
    MAINTENANCE = status
    return MAINTENANCE

@app.route('/createkey', methods=['GET'])
def create_key_endpoint():
    try:
        days = int(request.args.get('days', 0))
        devices = int(request.args.get('devices', 0))
        requests_count = int(request.args.get('requests', 0))
        
        if days <= 0 or devices <= 0 or requests_count <= 0:
            return jsonify({
                "error": "Invalid parameters. days, devices, requests must be positive numbers",
                "developer": "@ImmortalDady"
            }), 400
        
        key = create_key(devices, requests_count, days)
        return jsonify({
            "success": True,
            "key": key,
            "days": days,
            "device_limit": devices,
            "request_limit": requests_count,
            "developer": "@ImmortalDady"
        })
    except Exception as e:
        return jsonify({
            "error": str(e),
            "developer": "@ImmortalDady"
        }), 500

@app.route('/keys', methods=['GET'])
def keys_list_endpoint():
    try:
        keys = get_keys_list()
        return jsonify({
            "success": True,
            "total": len(keys),
            "keys": keys,
            "developer": "@ImmortalDady"
        })
    except Exception as e:
        return jsonify({
            "error": str(e),
            "developer": "@ImmortalDady"
        }), 500

@app.route('/revoke', methods=['POST'])
def revoke_endpoint():
    try:
        data = request.json
        key = data.get('key')
        
        if not key:
            return jsonify({
                "error": "Key required",
                "developer": "@ImmortalDady"
            }), 400
        
        if revoke_key(key):
            return jsonify({
                "success": True,
                "message": f"Key {key} revoked successfully",
                "developer": "@ImmortalDady"
            })
        else:
            return jsonify({
                "error": "Key not found",
                "developer": "@ImmortalDady"
            }), 404
    except Exception as e:
        return jsonify({
            "error": str(e),
            "developer": "@ImmortalDady"
        }), 500

@app.route('/maintenance', methods=['POST'])
def maintenance_endpoint():
    try:
        data = request.json
        status = data.get('status', '').lower()
        
        if status == 'on':
            set_maintenance(True)
            return jsonify({
                "success": True,
                "message": "Maintenance mode is ON",
                "developer": "@ImmortalDady"
            })
        elif status == 'off':
            set_maintenance(False)
            return jsonify({
                "success": True,
                "message": "Maintenance mode is OFF",
                "developer": "@ImmortalDady"
            })
        else:
            return jsonify({
                "error": "Invalid status. Use 'on' or 'off'",
                "developer": "@ImmortalDady"
            }), 400
    except Exception as e:
        return jsonify({
            "error": str(e),
            "developer": "@ImmortalDady"
        }), 500

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)