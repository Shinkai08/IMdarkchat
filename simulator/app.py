from flask import Flask, render_template, jsonify, request, redirect, url_for
from models import db, User, Asset, Portfolio, Transaction, GameState
import threading
import time
import random
import os
from datetime import datetime, timedelta

app = Flask(__name__)
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///simulator.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SECRET_KEY'] = 'secret_key_for_session'

db.init_app(app)

# Global simulation state control
SIMULATION_THREAD = None

def run_bot_logic():
    """
    Called every simulation tick.
    Bots check their status and make trades.
    """
    bots = User.query.filter_by(is_bot=True, is_active=True).all()
    assets = Asset.query.all()
    gs = GameState.query.first()

    if not assets or not gs:
        return

    for bot in bots:
        # 1. Bankruptcy Check
        # Calculate Net Worth
        portfolio_items = Portfolio.query.filter_by(user_id=bot.id).all()
        assets_val = 0
        for p in portfolio_items:
            asset = next((a for a in assets if a.symbol == p.asset_symbol), None)
            if asset:
                 val = p.quantity * asset.price
                 if asset.asset_type == 'crypto':
                     val *= gs.usdt_usd_rate
                 assets_val += val

        net_worth = bot.balance_usd + (bot.balance_usdt * gs.usdt_usd_rate) + assets_val - (bot.loan_principal + bot.loan_interest_accrued)

        # Explosion Threshold (e.g., $2000)
        # Only check if active and hasn't already taken a shark loan (rate < 0.05)
        # If they already have a shark loan and are still broke, they are forced to quit eventually or just suffer.
        current_rate = bot.interest_rate if bot.interest_rate else 0.005

        if net_worth < 2000:
            if current_rate >= 0.05:
                # Already took a shark loan and failed again -> Quit
                bot.is_active = False
            else:
                # Decision: Quit or Shark Loan
                decision = random.choice(['quit', 'shark_loan'])
                if decision == 'quit':
                    bot.is_active = False
                else:
                    # Shark Loan: Borrow 50k at 5% daily interest
                    bot.balance_usd += 50000.0
                    bot.loan_principal += 50000.0
                    bot.interest_rate = 0.05 # 5% per day
                    bot.last_interest_update = gs.game_time
                    # Don't skip trading, let them try to use the money

        # 2. Trading Logic (Simple Random)
        # 10% chance to trade per tick
        if random.random() < 0.1:
            action = random.choice(['buy', 'sell'])
            # Select asset based on strategy preference
            target_asset = None

            # Simple weighting
            stocks = [a for a in assets if a.asset_type == 'stock']
            cryptos = [a for a in assets if a.asset_type == 'crypto']

            if bot.bot_strategy == 'conservative':
                # Mostly stocks
                 if random.random() < 0.8: target_asset = random.choice(stocks)
                 else: target_asset = random.choice(cryptos)
            elif bot.bot_strategy == 'aggressive':
                # Mostly crypto
                 if random.random() < 0.3: target_asset = random.choice(stocks)
                 else: target_asset = random.choice(cryptos)
            elif bot.bot_strategy == 'degen':
                 # Only crypto
                 target_asset = random.choice(cryptos)
            else:
                 target_asset = random.choice(assets)

            if not target_asset: continue

            # Execute Trade logic (Simplified duplicate of API logic)
            # Check balances
            currency = 'USD' if target_asset.asset_type == 'stock' else 'USDT'
            price = target_asset.price

            # Determine Quantity (Buy with 10% of cash, Sell 25% of holdings)
            qty = 0

            if action == 'buy':
                max_spend = 0
                if currency == 'USD':
                    max_spend = bot.balance_usd * 0.1
                else:
                    # Auto Exchange if needed?
                    # For simplicity, if Degen needs USDT and has none, swap USD.
                    if currency == 'USDT' and bot.balance_usdt < 100 and bot.balance_usd > 1000:
                        # Swap logic
                        swap_amt = bot.balance_usd * 0.5
                        bot.balance_usd -= swap_amt
                        bot.balance_usdt += swap_amt / gs.usdt_usd_rate

                    max_spend = bot.balance_usdt * 0.1

                if max_spend > 10:
                    qty = max_spend / price

            elif action == 'sell':
                # Check holding
                p_item = Portfolio.query.filter_by(user_id=bot.id, asset_symbol=target_asset.symbol).first()
                if p_item and p_item.quantity > 0:
                    qty = p_item.quantity * 0.25

            if qty > 0:
                # Apply Trade
                p_item = Portfolio.query.filter_by(user_id=bot.id, asset_symbol=target_asset.symbol).first()
                if not p_item:
                    p_item = Portfolio(user_id=bot.id, asset_symbol=target_asset.symbol, quantity=0, average_cost=0)
                    db.session.add(p_item)

                total_cost = qty * price

                if action == 'buy':
                    if currency == 'USD' and bot.balance_usd >= total_cost:
                        bot.balance_usd -= total_cost
                        p_item.quantity += qty
                        # Avg cost update skipped for bots to save space/logic complexity
                    elif currency == 'USDT' and bot.balance_usdt >= total_cost:
                        bot.balance_usdt -= total_cost
                        p_item.quantity += qty
                elif action == 'sell':
                    if p_item.quantity >= qty:
                        p_item.quantity -= qty
                        if currency == 'USD':
                            bot.balance_usd += total_cost
                        else:
                            bot.balance_usdt += total_cost

def simulation_loop(app):
    """
    Background thread to simulate market movements and time.
    Real 1 sec = Game 1 min.
    """
    with app.app_context():
        print("Simulation started.")
        while True:
            try:
                # 1. Advance Time (Real 1s = Game 1m)
                gs = GameState.query.first()
                if not gs:
                    continue # Should be init

                # Advance 1 minute
                gs.game_time += timedelta(minutes=1)
                current_game_time = gs.game_time

                # 2. Update Asset Prices
                assets = Asset.query.all()
                for asset in assets:
                    # Random walk: price changes by random % within volatility
                    # Reduce volatility for smoother updates every second?
                    # If volatility is 0.02 (2%), that's huge for 1 minute.
                    # Let's adjust volatility to be appropriate for 1 minute ticks.
                    # Annual vol 20% -> Daily ~1-2% -> Minute is tiny.
                    # But this is a game, we want action.
                    # Let's say volatility attribute is "max change per tick".
                    change_pct = random.uniform(-asset.volatility, asset.volatility)
                    asset.price = max(0.01, asset.price * (1 + change_pct))

                # 3. Update USDT/USD Rate (Target 1.0, fluctuate small)
                # Mean reversion to 1.0
                diff = 1.0 - gs.usdt_usd_rate
                change = random.uniform(-0.002, 0.002) + (diff * 0.1)
                gs.usdt_usd_rate += change

                # 4. Interest Calculation (Daily)
                # We check every user. Efficient enough for local single player.
                users_with_loans = User.query.filter(User.loan_principal > 0).all()
                for user in users_with_loans:
                    # check time diff
                    time_diff = current_game_time - user.last_interest_update
                    if time_diff >= timedelta(days=1):
                        # Add daily interest (Based on user rate)
                        rate = user.interest_rate if user.interest_rate else 0.005
                        interest = user.loan_principal * rate
                        user.loan_interest_accrued += interest
                        user.last_interest_update = current_game_time

                # 5. Bot Logic
                run_bot_logic()

                db.session.commit()

            except Exception as e:
                print(f"Simulation Error: {e}")
                db.session.rollback()

            time.sleep(1)

def init_db():
    with app.app_context():
        db.create_all()

        # Create Default User if not exists
        if not User.query.filter_by(username='player1').first():
            user = User(username='player1', balance_usd=50000.0)
            db.session.add(user)

        # Create Bots
        bots_data = [
            {'name': 'AI_Conservative', 'strategy': 'conservative'},
            {'name': 'AI_Aggressive', 'strategy': 'aggressive'},
            {'name': 'AI_Trader', 'strategy': 'trader'},
            {'name': 'AI_Degen', 'strategy': 'degen'},
        ]

        for b in bots_data:
            if not User.query.filter_by(username=b['name']).first():
                bot = User(
                    username=b['name'],
                    balance_usd=50000.0,
                    is_bot=True,
                    bot_strategy=b['strategy']
                )
                db.session.add(bot)

        # Create Initial Assets if not exists
        if not Asset.query.first():
            initial_assets = [
                # Stocks (Trade in USD) - Volatility scaled for 1-min updates. 0.002 = 0.2% per min
                {'symbol': 'AAPL', 'name': 'Apple Inc.', 'type': 'stock', 'price': 150.0, 'vol': 0.001},
                {'symbol': 'TSLA', 'name': 'Tesla Inc.', 'type': 'stock', 'price': 250.0, 'vol': 0.003},
                {'symbol': 'NVDA', 'name': 'NVIDIA Corp.', 'type': 'stock', 'price': 450.0, 'vol': 0.002},
                {'symbol': 'GOOGL', 'name': 'Alphabet Inc.', 'type': 'stock', 'price': 130.0, 'vol': 0.001},
                # Crypto (Trade in USDT) - Higher Volatility
                {'symbol': 'BTC', 'name': 'Bitcoin', 'type': 'crypto', 'price': 30000.0, 'vol': 0.005},
                {'symbol': 'ETH', 'name': 'Ethereum', 'type': 'crypto', 'price': 1800.0, 'vol': 0.006},
                {'symbol': 'SOL', 'name': 'Solana', 'type': 'crypto', 'price': 20.0, 'vol': 0.008},
                {'symbol': 'DOGE', 'name': 'Dogecoin', 'type': 'crypto', 'price': 0.07, 'vol': 0.01},
            ]

            for asset_data in initial_assets:
                asset = Asset(
                    symbol=asset_data['symbol'],
                    name=asset_data['name'],
                    asset_type=asset_data['type'],
                    price=asset_data['price'],
                    volatility=asset_data['vol']
                )
                db.session.add(asset)

        # Init Game State
        if not GameState.query.first():
            gs = GameState(usdt_usd_rate=1.0)
            db.session.add(gs)

        db.session.commit()

# --- Routes --- (Placeholders for now)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/portfolio')
def portfolio():
    return render_template('portfolio.html')

@app.route('/bank')
def bank():
    return render_template('bank.html')

@app.route('/exchange')
def exchange_page():
    return render_template('exchange.html')

@app.route('/leaderboard')
def leaderboard_page():
    return render_template('leaderboard.html')

# --- API Endpoints ---

@app.route('/api/status')
def api_status():
    user = User.query.filter_by(username='player1').first()
    gs = GameState.query.first()
    assets = Asset.query.all()

    # Calculate Net Worth
    # Net Worth = USD + (USDT * Rate) + (StockValue) + (CryptoValue * Rate) - Loan
    portfolio_items = Portfolio.query.filter_by(user_id=user.id).all()
    holdings = {p.asset_symbol: p.quantity for p in portfolio_items}

    assets_data = []
    total_assets_val = 0

    for a in assets:
        qty = holdings.get(a.symbol, 0)
        assets_data.append({
            'symbol': a.symbol,
            'name': a.name,
            'type': a.asset_type,
            'price': a.price,
            'volatility': a.volatility,
            'change_24h': 0, # TODO: Track 24h change
            'owned': qty
        })
        val = qty * a.price
        if a.asset_type == 'crypto':
            val *= gs.usdt_usd_rate
        total_assets_val += val

    net_worth = user.balance_usd + (user.balance_usdt * gs.usdt_usd_rate) + total_assets_val - (user.loan_principal + user.loan_interest_accrued)

    return jsonify({
        'game_time': gs.game_time.strftime("%Y-%m-%d %H:%M"),
        'usdt_rate': gs.usdt_usd_rate,
        'user': {
            'username': user.username,
            'balance_usd': user.balance_usd,
            'balance_usdt': user.balance_usdt,
            'net_worth': net_worth,
            'loan': user.loan_principal,
            'interest': user.loan_interest_accrued
        },
        'assets': assets_data
    })

@app.route('/api/exchange', methods=['POST'])
def api_exchange():
    data = request.json
    amount = float(data.get('amount', 0))
    direction = data.get('direction') # 'usd_to_usdt' or 'usdt_to_usd'

    if amount <= 0:
        return jsonify({'error': 'Invalid amount'}), 400

    user = User.query.filter_by(username='player1').first()
    gs = GameState.query.first()
    rate = gs.usdt_usd_rate

    if direction == 'usd_to_usdt':
        cost_usd = amount * rate # Wait, 1 USDT = rate USD? Usually rate is USD/USDT?
        # If rate is 1.0, 1 USDT = 1 USD.
        # If rate is 1.1, 1 USDT = 1.1 USD.
        # Buying USDT: Cost in USD = Amount(USDT) * Rate.
        # BUT usually user inputs "How much USD I want to spend" or "How much USDT I want".
        # Let's assume input 'amount' is the source currency amount?
        # Let's clarify: Input 'amount' is always the amount the user WANTS TO GET? Or SPEND?
        # Let's assume `amount` is the amount of SOURCE currency to swap.

        # Implementation: amount is SOURCE currency.
        # usd_to_usdt: User gives `amount` USD. Gets `amount / rate` USDT.
        if user.balance_usd < amount:
            return jsonify({'error': 'Insufficient USD'}), 400

        received_usdt = amount / rate
        user.balance_usd -= amount
        user.balance_usdt += received_usdt

        # Log Transaction
        tx = Transaction(user_id=user.id, action='EXCHANGE', asset_symbol='USDT',
                         amount=received_usdt, price=rate, total=amount)
        db.session.add(tx)

    elif direction == 'usdt_to_usd':
        # usdt_to_usd: User gives `amount` USDT. Gets `amount * rate` USD.
        if user.balance_usdt < amount:
            return jsonify({'error': 'Insufficient USDT'}), 400

        received_usd = amount * rate
        user.balance_usdt -= amount
        user.balance_usd += received_usd

        tx = Transaction(user_id=user.id, action='EXCHANGE', asset_symbol='USD',
                         amount=received_usd, price=rate, total=amount) # Total is value in USD roughly
        db.session.add(tx)
    else:
        return jsonify({'error': 'Invalid direction'}), 400

    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/trade', methods=['POST'])
def api_trade():
    data = request.json
    symbol = data.get('symbol')
    action = data.get('action') # 'buy' or 'sell'
    qty = float(data.get('quantity', 0))

    if qty <= 0:
         return jsonify({'error': 'Invalid quantity'}), 400

    user = User.query.filter_by(username='player1').first()
    asset = Asset.query.filter_by(symbol=symbol).first()

    if not asset:
        return jsonify({'error': 'Asset not found'}), 404

    # Determine currency
    currency = 'USD' if asset.asset_type == 'stock' else 'USDT'
    price = asset.price
    total_cost = price * qty

    portfolio_item = Portfolio.query.filter_by(user_id=user.id, asset_symbol=symbol).first()
    if not portfolio_item:
        portfolio_item = Portfolio(user_id=user.id, asset_symbol=symbol, quantity=0, average_cost=0)
        db.session.add(portfolio_item)

    if action == 'buy':
        if currency == 'USD':
            if user.balance_usd < total_cost:
                return jsonify({'error': 'Insufficient USD'}), 400
            user.balance_usd -= total_cost
        else:
            if user.balance_usdt < total_cost:
                return jsonify({'error': 'Insufficient USDT'}), 400
            user.balance_usdt -= total_cost

        # Update Average Cost
        # new_avg = ((old_qty * old_avg) + (new_qty * price)) / (old_qty + new_qty)
        old_total_val = portfolio_item.quantity * portfolio_item.average_cost
        portfolio_item.quantity += qty
        portfolio_item.average_cost = (old_total_val + total_cost) / portfolio_item.quantity

    elif action == 'sell':
        if portfolio_item.quantity < qty:
            return jsonify({'error': 'Insufficient holdings'}), 400

        portfolio_item.quantity -= qty

        if currency == 'USD':
            user.balance_usd += total_cost
        else:
            user.balance_usdt += total_cost

    else:
        return jsonify({'error': 'Invalid action'}), 400

    tx = Transaction(user_id=user.id, action=action.upper(), asset_symbol=symbol,
                     amount=qty, price=price, total=total_cost)
    db.session.add(tx)
    db.session.commit()

    return jsonify({'success': True})

@app.route('/api/loan', methods=['POST'])
def api_loan():
    data = request.json
    action = data.get('action') # 'borrow' or 'repay'
    amount = float(data.get('amount', 0))

    if amount <= 0:
        return jsonify({'error': 'Invalid amount'}), 400

    user = User.query.filter_by(username='player1').first()
    gs = GameState.query.first()

    if action == 'borrow':
        # Limit max loan? E.g. 2x Net Worth? For now, no limit, let them go wild.
        user.balance_usd += amount
        user.loan_principal += amount
        # Initialize interest timer if first loan
        if user.loan_principal == amount: # Was 0
             user.last_interest_update = gs.game_time

    elif action == 'repay':
        total_debt = user.loan_principal + user.loan_interest_accrued
        if amount > total_debt:
             amount = total_debt # Cap at total debt

        if user.balance_usd < amount:
            return jsonify({'error': 'Insufficient USD'}), 400

        user.balance_usd -= amount

        # Pay interest first
        if amount <= user.loan_interest_accrued:
            user.loan_interest_accrued -= amount
        else:
            remaining = amount - user.loan_interest_accrued
            user.loan_interest_accrued = 0
            user.loan_principal -= remaining

    else:
         return jsonify({'error': 'Invalid action'}), 400

    db.session.commit()
    return jsonify({'success': True})

@app.route('/api/leaderboard')
def api_leaderboard():
    users = User.query.all()
    gs = GameState.query.first()
    assets = Asset.query.all()

    ranking = []

    # Pre-fetch portfolios to avoid N+1 query problem logic (simplified here)
    all_portfolios = Portfolio.query.all()
    portfolios_by_user = {}
    for p in all_portfolios:
        if p.user_id not in portfolios_by_user: portfolios_by_user[p.user_id] = []
        portfolios_by_user[p.user_id].append(p)

    for u in users:
        # Calculate Net Worth
        p_items = portfolios_by_user.get(u.id, [])
        assets_val = 0
        for p in p_items:
             # Find asset price (inefficient lookup but list is small)
             asset = next((a for a in assets if a.symbol == p.asset_symbol), None)
             if asset:
                 val = p.quantity * asset.price
                 if asset.asset_type == 'crypto':
                     val *= gs.usdt_usd_rate
                 assets_val += val

        net_worth = u.balance_usd + (u.balance_usdt * gs.usdt_usd_rate) + assets_val - (u.loan_principal + u.loan_interest_accrued)

        status = "Active"
        if not u.is_active: status = "Bankrupt/Quit"
        if u.interest_rate and u.interest_rate > 0.01: status = "High Risk (Shark Loan)"

        ranking.append({
            'username': u.username,
            'is_bot': u.is_bot,
            'strategy': u.bot_strategy if u.is_bot else None,
            'net_worth': net_worth,
            'status': status,
            'is_me': (u.username == 'player1')
        })

    # Sort by Net Worth Descending
    ranking.sort(key=lambda x: x['net_worth'], reverse=True)

    return jsonify(ranking)

# Start Simulation on App Start (Avoid double run in debug)
def start_simulation():
    global SIMULATION_THREAD
    # In Flask debug mode, the reloader spawns a child process.
    # WERKZEUG_RUN_MAIN is set in that child process.
    # We want to run only in that child process.
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
        if SIMULATION_THREAD is None:
            SIMULATION_THREAD = threading.Thread(target=simulation_loop, args=(app,), daemon=True)
            SIMULATION_THREAD.start()

if __name__ == '__main__':
    init_db()
    start_simulation()
    app.run(host='0.0.0.0', debug=True, port=5000)
