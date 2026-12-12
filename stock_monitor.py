
import json
import os
import re
import sys
from pathlib import Path

import requests
from playwright.sync_api import sync_playwright

PRODUCT_URL = (
    "https://www.backcountry.com/"
    "mad-rock-d2.one-hv-climbing-shoe"
)

TARGET_SIZE = re.compile(r"^10\.5$")
STATE_FILE = Path("stock_state.json")


def send_telegram(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        raise RuntimeError("Missing Telegram GitHub secrets.")

    response = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={
            "chat_id": chat_id,
            "text": message
        },
        timeout=20
    )
    response.raise_for_status()

    if not response.json().get("ok"):
        raise RuntimeError("Telegram message failed.")


def check_stock():
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page()

        try:
            page.goto(
                PRODUCT_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )
            page.wait_for_timeout(6000)

            body = page.locator("body").inner_text()

            # A blocked or unreadable page is not proof of no stock.
            if len(body.strip()) < 200:
                return "UNKNOWN"

            # Look for visible size choices.
            candidates = page.locator(
                "button, [role='button'], "
                "[role='radio'], label"
            )

            size_options = []
            target = None

            for i in range(min(candidates.count(), 500)):
                item = candidates.nth(i)

                try:
                    if not item.is_visible():
                        continue

                    label = (
                        item.inner_text(timeout=500) or ""
                    ).strip()

                    # Accept only controls displaying a standalone
                    # shoe-size number, not arbitrary text.
                    if re.fullmatch(
                        r"\d{1,2}(?:\.5)?",
                        label
                    ):
                        size_options.append(item)

                        if TARGET_SIZE.fullmatch(label):
                            target = item

                except Exception:
                    continue

            # Also inspect native dropdowns.
            selects = page.locator("select")

            for i in range(min(selects.count(), 20)):
                select = selects.nth(i)

                try:
                    if not select.is_visible():
                        continue

                    options = select.locator("option")

                    for j in range(options.count()):
                        option = options.nth(j)
                        label = (
                            option.inner_text() or ""
                        ).strip()

                        if TARGET_SIZE.fullmatch(label):
                            if option.is_disabled():
                                return "OUT_OF_STOCK"

                            value = option.get_attribute("value")

                            if value:
                                select.select_option(value)
                                target = select
                                break

                except Exception:
                    continue

            if target is None:
                if size_options:
                    return "OUT_OF_STOCK"

                return "UNKNOWN"

            try:
                if target.is_disabled():
                    return "OUT_OF_STOCK"

                # Select the requested size.
                tag = target.evaluate(
                    "(element) => element.tagName.toLowerCase()"
                )

                if tag != "select":
                    target.click(timeout=5000)

                page.wait_for_timeout(1500)

            except Exception:
                return "UNKNOWN"

            # Confirm Add to Cart is enabled AFTER selecting 10.5.
            buttons = page.get_by_role(
                "button",
                name=re.compile(r"add to (bag|cart)", re.I)
            )

            for i in range(min(buttons.count(), 10)):
                button = buttons.nth(i)

                try:
                    if button.is_visible() and button.is_enabled():
                        return "IN_STOCK"
                except Exception:
                    continue

            return "OUT_OF_STOCK"

        except Exception as error:
            print(f"Stock check error: {error}", file=sys.stderr)
            return "UNKNOWN"

        finally:
            browser.close()


def get_previous_status():
    try:
        data = json.loads(
            STATE_FILE.read_text(encoding="utf-8")
        )
        return data.get("status")
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_status(status):
    STATE_FILE.write_text(
        json.dumps({"status": status}, indent=2) + "\n",
        encoding="utf-8"
    )


def main():
    previous = get_previous_status()
    current = check_stock()

    print(f"Previous status: {previous}")
    print(f"Current status: {current}")

    if current == "IN_STOCK" and previous != "IN_STOCK":
        send_telegram(
            "🎉 BACKCOUNTRY STOCK ALERT!\n\n"
            "Mad Rock D2.One HV\n"
            "Men's size 10.5 may be available!\n\n"
            f"{PRODUCT_URL}"
        )

    elif current == "UNKNOWN":
        print("Could not verify availability. No alert sent.")

    save_status(current)


if __name__ == "__main__":
    main()
