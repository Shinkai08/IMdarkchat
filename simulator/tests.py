import unittest
import json
from app import app, db, User, Asset, GameState
from datetime import datetime, timedelta

class SimulatorTestCase(unittest.TestCase):
    def setUp(self):
        app.config['TESTING'] = True
        app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///:memory:'
        self.app = app.test_client()

        with app.app_context():
            db.drop_all() # Ensure clean state
            db.create_all()
            user = User(username='player1', balance_usd=50000.0)
            db.session.add(user)
            gs = GameState(usdt_usd_rate=1.0)
            db.session.add(gs)
            asset = Asset(symbol='AAPL', name='Apple', asset_type='stock', price=150.0)
            db.session.add(asset)
            asset_crypto = Asset(symbol='BTC', name='Bitcoin', asset_type='crypto', price=30000.0)
            db.session.add(asset_crypto)
            db.session.commit()

    def tearDown(self):
        with app.app_context():
            db.session.remove()
            db.drop_all()

    def test_status(self):
        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        self.assertEqual(data['user']['username'], 'player1')
        self.assertEqual(data['user']['balance_usd'], 50000.0)

    def test_exchange_usd_to_usdt(self):
        # Buy 1000 USD worth of USDT at rate 1.0
        rv = self.app.post('/api/exchange', json={'direction': 'usd_to_usdt', 'amount': 1000})
        self.assertEqual(rv.status_code, 200)

        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        self.assertEqual(data['user']['balance_usd'], 49000.0)
        self.assertEqual(data['user']['balance_usdt'], 1000.0)

    def test_trade_stock(self):
        # Buy 10 AAPL
        rv = self.app.post('/api/trade', json={'symbol': 'AAPL', 'action': 'buy', 'quantity': 10})
        self.assertEqual(rv.status_code, 200)

        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        # Cost = 150 * 10 = 1500
        self.assertEqual(data['user']['balance_usd'], 48500.0)

        # Check holdings
        assets = data['assets']
        aapl = next(a for a in assets if a['symbol'] == 'AAPL')
        self.assertEqual(aapl['owned'], 10)

    def test_loan(self):
        # Borrow 10000
        rv = self.app.post('/api/loan', json={'action': 'borrow', 'amount': 10000})
        self.assertEqual(rv.status_code, 200)

        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        self.assertEqual(data['user']['balance_usd'], 60000.0)
        self.assertEqual(data['user']['loan'], 10000.0)

        # Repay 5000
        rv = self.app.post('/api/loan', json={'action': 'repay', 'amount': 5000})
        self.assertEqual(rv.status_code, 200)

        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        self.assertEqual(data['user']['balance_usd'], 55000.0)
        self.assertEqual(data['user']['loan'], 5000.0)

    def test_crypto_trade_requires_usdt(self):
        # Try buying BTC with 0 USDT -> Should Fail
        rv = self.app.post('/api/trade', json={'symbol': 'BTC', 'action': 'buy', 'quantity': 0.1})
        self.assertEqual(rv.status_code, 400) # Insufficient USDT

        # Exchange first
        self.app.post('/api/exchange', json={'direction': 'usd_to_usdt', 'amount': 5000})

        # Now Buy BTC (Price 30000, 0.1 qty = 3000 USDT)
        rv = self.app.post('/api/trade', json={'symbol': 'BTC', 'action': 'buy', 'quantity': 0.1})
        self.assertEqual(rv.status_code, 200)

        rv = self.app.get('/api/status')
        data = json.loads(rv.data)
        # Spent 3000 USDT. Balance was 5000. Remaining 2000.
        self.assertEqual(data['user']['balance_usdt'], 2000.0)

if __name__ == '__main__':
    unittest.main()
