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

STATE_FILE = Path("stock_state.json")

# Look for Men's 10.5, including labels such as:
# Men's 10.5 / Women's 12.0
TARGET_SIZE = re.compile(
    TARGET_SIZE = re.compile(
    r"Mens\s*10\.5",
    re.IGNORECASE
)
    re.IGNORECASE
)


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

        page = browser.new_page(
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        )

        try:
            page.goto(
                PRODUCT_URL,
                wait_until="domcontentloaded",
                timeout=60000
            )

            page.wait_for_timeout(6000)

            body = page.locator("body").inner_text()

            print("PAGE TITLE:", page.title())
            print("PAGE TEXT:", body[:3000])

            if len(body.strip()) < 200:
                print("Page appears blocked or unreadable.")
                return "UNKNOWN"

            # Search the entire page for Men's 10.5.
            if not TARGET_SIZE.search(body):
                print("Men's 10.5 was not found on the page.")
                return "UNKNOWN"

            print("Men's 10.5 FOUND on page!")

            # Find the actual visible size control.
            candidates = page.locator(
                "button, [role='button'], "
                "[role='radio'], label, option"
            )

            matching_controls = []

            for i in range(min(candidates.count(), 500)):
                item = candidates.nth(i)

                try:
                    if not item.is_visible():
                        continue

                    label = (
                        item.inner_text(timeout=500) or ""
                    ).strip()

                    aria = (
                        item.get_attribute("aria-label") or ""
                    )

                    value = (
                        item.get_attribute("value") or ""
                    )

                    combined = f"{label} {aria} {value}"

                    if TARGET_SIZE.search(combined):
                        matching_controls.append(item)

                except Exception:
                    continue

            if not matching_controls:
                print(
                    "Size text found, but no matching "
                    "selectable control was identified."
                )
                return "UNKNOWN"

            # Check whether the matching control is disabled.
            for control in matching_controls:
                try:
                    disabled = control.is_disabled()

                    aria_disabled = (
                        control.get_attribute("aria-disabled")
                    )

                    if disabled or aria_disabled == "true":
                        print("Target size is disabled.")
                        return "OUT_OF_STOCK"

                except Exception:
                    continue

            # Select the target size if it is a native option.
            for control in matching_controls:
                try:
                    tag = control.evaluate(
                        "(el) => el.tagName.toLowerCase()"
                    )

                    if tag == "option":
                        select = control.locator("xpath=..")
                        value = control.get_attribute("value")

                        if value:
                            select.select_option(value)
                            break
                    else:
                        control.click(timeout=5000)
                        break

                except Exception as error:
                    print("Could not select size:", error)
                    return "UNKNOWN"

            page.wait_for_timeout(1500)

            # Confirm Add to Cart is enabled.
            buttons = page.get_by_role(
                "button",
                name=re.compile(
                    r"add to (bag|cart)",
                    re.IGNORECASE
                )
            )

            for i in range(min(buttons.count(), 10)):
                button = buttons.nth(i)

                try:
                    if button.is_visible() and button.is_enabled():
                        print("Add to Cart is enabled.")
                        return "IN_STOCK"

                except Exception:
                    continue

            print("Add to Cart is not enabled.")
            return "OUT_OF_STOCK"

        except Exception as error:
            print(
                f"Stock check error: {error}",
                file=sys.stderr
            )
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
        print(
            "Could not verify availability. "
            "No alert sent."
        )

    save_status(current)


if __name__ == "__main__":
    main()