from datetime import datetime, timedelta
from models import db, Client, ClientTransaction
from sqlalchemy import func
from ip_enrichment import enrich_ip


def calculate_features(client_id, current_txn):

    # 🔹 Fetch client
    client = Client.query.filter_by(id=client_id).first()

    if not client:
        raise Exception("Client not found")

    # 🔹 account_age_days
    account_age_days = (datetime.utcnow() - client.created_at).days

    # 🔹 total_transactions
    total_transactions = db.session.query(func.count(ClientTransaction.id)) \
        .filter_by(client_id=client_id).scalar() or 0

    # 🔹 failed_payments
    failed_payments = db.session.query(func.count(ClientTransaction.id)) \
        .filter_by(client_id=client_id, status="FAILED").scalar() or 0

    # 🔹 txn_count_last_1h
    one_hour_ago = datetime.utcnow() - timedelta(hours=1)

    txn_count_last_1h = db.session.query(func.count(ClientTransaction.id)) \
        .filter(
            ClientTransaction.client_id == client_id,
            ClientTransaction.timestamp >= one_hour_ago
        ).scalar() or 0

    # 🔹 avg_amount_last_30d
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)

    avg_amount_last_30d = db.session.query(func.avg(ClientTransaction.amount)) \
        .filter(
            ClientTransaction.client_id == client_id,
            ClientTransaction.timestamp >= thirty_days_ago
        ).scalar() or 0

    # 🔹 is_first_transaction
    # Because transaction is already inserted before feature calculation
    is_first_transaction = 1 if total_transactions <= 1 else 0

    # 🔹 IP Enrichment
    ip_data = enrich_ip(current_txn.ip_address)

    is_vpn = 1 if ip_data.get("vpn") else 0
    ip_risk_score = ip_data.get("risk_score", 0)

    ip_country = ip_data.get("country")
    client_country = client.country

    location_mismatch = 1 if ip_country and client_country and ip_country != client_country else 0

    return {
        "account_age_days": account_age_days,
        "total_transactions": total_transactions,
        "failed_payments": failed_payments,
        "txn_count_last_1h": txn_count_last_1h,
        "avg_amount_last_30d": float(avg_amount_last_30d),
        "is_first_transaction": is_first_transaction,
        "is_vpn": is_vpn,
        "ip_risk_score": ip_risk_score,
        "location_mismatch": location_mismatch
    }
