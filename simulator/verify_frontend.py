from playwright.sync_api import sync_playwright
import time

def verify_app():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        # Wait for server to start
        time.sleep(3)

        try:
            # 1. Visit Dashboard
            page.goto("http://127.0.0.1:5000/")
            page.wait_for_selector('h2:has-text("Market Assets")')

            # Wait for JS to populate prices
            page.wait_for_timeout(2000)

            page.screenshot(path="/home/jules/verification/dashboard.png")
            print("Dashboard screenshot taken.")

            # 2. Visit Exchange
            page.click("text=Exchange")
            page.wait_for_selector("text=Currency Exchange")
            page.fill("#usd-in", "1000")
            page.wait_for_timeout(1000) # Wait for estimate update
            page.screenshot(path="/home/jules/verification/exchange.png")
            print("Exchange screenshot taken.")

            # 3. Visit Bank
            page.click("text=Bank")
            page.wait_for_selector("text=Bank & Loans")
            page.screenshot(path="/home/jules/verification/bank.png")
            print("Bank screenshot taken.")

            # 4. Visit Portfolio
            page.click("text=Portfolio")
            page.wait_for_selector("text=Your Portfolio")
            page.screenshot(path="/home/jules/verification/portfolio.png")
            print("Portfolio screenshot taken.")

        except Exception as e:
            print(f"Error: {e}")
        finally:
            browser.close()

if __name__ == "__main__":
    verify_app()
