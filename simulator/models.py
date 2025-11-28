from flask_sqlalchemy import SQLAlchemy
from datetime import datetime

db = SQLAlchemy()

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    balance_usd = db.Column(db.Float, default=50000.0)
    balance_usdt = db.Column(db.Float, default=0.0)

    # Loan details
    loan_principal = db.Column(db.Float, default=0.0)
    loan_interest_accrued = db.Column(db.Float, default=0.0) # Store accrued interest
    interest_rate = db.Column(db.Float, default=0.005) # Daily rate, default 0.5%
    last_interest_update = db.Column(db.DateTime, default=datetime.utcnow)

    # Bot details
    is_bot = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True) # If False, bot has quit
    bot_strategy = db.Column(db.String(20), nullable=True) # conservative, aggressive, degen

    portfolios = db.relationship('Portfolio', backref='user', lazy=True)
    transactions = db.relationship('Transaction', backref='user', lazy=True)

class Asset(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    symbol = db.Column(db.String(10), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    asset_type = db.Column(db.String(10), nullable=False) # 'stock' or 'crypto'
    price = db.Column(db.Float, nullable=False)
    volatility = db.Column(db.Float, default=0.02) # For simulation randomness

class Portfolio(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    asset_symbol = db.Column(db.String(10), nullable=False)
    quantity = db.Column(db.Float, default=0.0)
    average_cost = db.Column(db.Float, default=0.0)

class Transaction(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    action = db.Column(db.String(20), nullable=False) # BUY, SELL, EXCHANGE, LOAN, REPAY
    asset_symbol = db.Column(db.String(10)) # Nullable for Loans/Exchange
    amount = db.Column(db.Float, nullable=False) # Quantity or Amount
    price = db.Column(db.Float, nullable=False) # Price at transaction
    total = db.Column(db.Float, nullable=False) # Total value
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)

class GameState(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_time = db.Column(db.DateTime, default=datetime.utcnow)
    usdt_usd_rate = db.Column(db.Float, default=1.0)
