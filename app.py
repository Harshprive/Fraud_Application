from flask import Flask, request, jsonify
from models import db, Client, ClientAPIKey, ClientTransaction
from feature_engine import calculate_features
from datetime import datetime
from functools import wraps
from dotenv import load_dotenv
from flask_cors import CORS
import os
import requests

load_dotenv()

app = Flask(__name__)
allowed_origins = ["http://localhost:5173"]

frontend_url = os.getenv("FRONTEND_URL")
if frontend_url:
    allowed_origins.append(frontend_url)

CORS(
app,
resources={r"/*": {"origins": allowed_origins}},
allow_headers=["Content-Type", "Authorization", "x-api-key"],
methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
)

app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "supersecret")

db.init_app(app)

with app.app_context():
    db.create_all()

@app.route("/")
def home():
    return "Service is running"
# -----------------------------
# SIGNUP
# -----------------------------
@app.route("/signup", methods=["POST"])
def signup():
    data = request.json

    username = data.get("username")
    email = data.get("email")
    password = data.get("password")

    if not username or not email or not password:
        return jsonify({"error": "All fields required"}), 400

    if Client.query.filter_by(email=email).first():
        return jsonify({"error": "Email already exists"}), 400

    client = Client(username=username, email=email)
    client.set_password(password)

    db.session.add(client)
    db.session.commit()

    return jsonify({"message": "Account created successfully"})
    

# -----------------------------
# LOGIN
# -----------------------------
@app.route("/login", methods=["POST"])
def login():
    data = request.json

    email = data.get("email")
    password = data.get("password")

    client = Client.query.filter_by(email=email).first()

    if not client or not client.check_password(password):
        return jsonify({"error": "Invalid credentials"}), 401

    return jsonify({"message": "Login successful", "client_id": client.id})


# -----------------------------
# GENERATE API KEY
# -----------------------------
@app.route("/generate-api-key", methods=["POST"])
def generate_api_key():
    data = request.json
    client_id = data.get("client_id")

    client = Client.query.get(client_id)
    if not client:
        return jsonify({"error": "Client not found"}), 404

    api_key = ClientAPIKey.generate_api_key()

    key = ClientAPIKey(
        client_id=client.id,
        api_key=api_key
    )

    db.session.add(key)
    db.session.commit()

    return jsonify({"api_key": api_key})


# -----------------------------
# API KEY MIDDLEWARE
# -----------------------------
def require_api_key(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        api_key = request.headers.get("x-api-key")

        if not api_key:
            return jsonify({"error": "API key required"}), 401

        key = ClientAPIKey.query.filter_by(api_key=api_key).first()
        if not key:
            return jsonify({"error": "Invalid API key"}), 403

        request.current_client = key.client_id
        return f(*args, **kwargs)

    return decorated


# -----------------------------
# CALL ML SERVICE
# -----------------------------
def call_prediction_api(payload):
    prediction_api = os.getenv("PRIDICTION_API")

    response = requests.post(
        prediction_api,
        json=payload,
        timeout=5
    )

    return response


# -----------------------------
# PROTECTED TRANSACTION
# -----------------------------
@app.route("/transaction", methods=["POST"])
@require_api_key
def create_transaction():
    try:
        data = request.json

        txn = ClientTransaction(
            client_id=request.current_client,
            amount=data["amount"],
            payment_method=data["payment_method"],
            timestamp=datetime.fromisoformat(data["timestamp"].replace("Z", "")),
            ip_address=data["ip_address"],
            device_type=data["device_type"],
            status="SUCCESS"
        )

        db.session.add(txn)
        db.session.commit()

        features = calculate_features(request.current_client, txn)

        payload = {
            "account_age_days": int(features["account_age_days"]),
            "total_transactions": int(features["total_transactions"]),
            "failed_payments": int(features["failed_payments"]),
            "txn_count_last_1h": int(features["txn_count_last_1h"]),
            "avg_amount_last_30d": float(features["avg_amount_last_30d"]),
            "is_vpn": int(features["is_vpn"]),
            "location_mismatch": int(features["location_mismatch"]),
            "transaction_amount": float(txn.amount),
            "transaction_hour": int(txn.timestamp.hour)
        }

        prediction_response = call_prediction_api(payload)

        return jsonify(prediction_response.json()), prediction_response.status_code

    except Exception as e:
        return jsonify({"error": str(e)}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)
