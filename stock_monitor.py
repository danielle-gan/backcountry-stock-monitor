import json
import os
import re
import sys
from pathlib import Path

import requests
from bs4 import BeautifulSoup

PRODUCT_URL = (
    "https://www.backcountry.com/"
    "mad-rock-d2.one-hv-climbing-shoe"
)

STATE_FILE = Path("stock_state.json")

TARGET_SIZE = re.compile(
    r"Mens\s*10\.5\s*/\s*Womens\s*12\.0",
    re.IGNORECASE
)

SIZE_PATTERN = re.compile(
    r"Mens\s*(\d+(?:\.5)?)\s*/\s*Womens\s*(\d+(?:\.5)?)",
    re.IGNORECASE
)


def send_telegram(message):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token or not chat_id:
        raise RuntimeError("Missing Telegram secrets.")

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
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 "
            "like Mac OS X) AppleWebKit/605.1.15 "
            "(KHTML, like Gecko) Version/17.0 "
            "Mobile/15E148 Safari/604.1"
        ),
        "Accept-Language": "en-US,en;q=0.9"
    }

    try:
        response = requests.get(
            PRODUCT_URL,
            headers=headers,
            timeout=30
        )

        print("HTTP STATUS:", response.status_code)

        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        title = soup.title.get_text(strip=True) if soup.title else ""
        body = soup.get_text(" ", strip=True)

        print("PAGE TITLE:", title)
        print("PAGE TEXT LENGTH:", len(body))

        # Detect security challenges.
        challenge_terms = [
            "confirm you are human",
            "complete the security check",
            "verify you are human"
        ]

        if any(term in body.lower() for term in challenge_terms):
            print("Security challenge detected.")
            return "UNKNOWN"

        # Confirm we received the actual product page.
        if "D2.ONE HV" not in title and "D2.ONE HV" not in body:
            print("Product page not recognized.")
            return "UNKNOWN"

        if len(body) < 500:
            print("Page content is too short.")
            return "UNKNOWN"

        # Include text and attributes from size controls.
        control_text = []

        for element in soup.find_all(
            ["button", "option", "label", "input"]
        ):
            control_text.append(element.get_text(" ", strip=True))

            for attribute in [
                "aria-label",
                "value",
                "title"
            ]:
                value = element.get(attribute)

                if value:
                    control_text.append(str(value))

        searchable_text = body + " " + " ".join(control_text)

        sizes = set(
            SIZE_PATTERN.findall(searchable_text)
        )

        print("SIZE OPTIONS FOUND:", sorted(sizes))

        # Require recognizable size options before deciding.
        if len(sizes) == 0:
            print("Could not identify the size selector.")
            return "UNKNOWN"

        # Target size is present in the size options.
        if TARGET_SIZE.search(searchable_text):
            print("MEN'S 10.5 FOUND!")
            return "IN_STOCK"

        print("MEN'S 10.5 NOT FOUND.")
        return "OUT_OF_STOCK"

    except requests.RequestException as error:
        print("Request error:", error, file=sys.stderr)
        return "UNKNOWN"

    except Exception as error:
        print("Unexpected error:", error, file=sys.stderr)
        return "UNKNOWN"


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

    print("Previous status:", previous)
    print("Current status:", current)

    if current == "IN_STOCK" and previous != "IN_STOCK":
        send_telegram(
            "🎉 BACKCOUNTRY STOCK ALERT!\n\n"
            "Mad Rock D2.One HV\n"
            "Men's size 10.5 may be available!\n\n"
            f"{PRODUCT_URL}"
        )

        print("Telegram alert sent!")

    elif current == "UNKNOWN":
        print("Could not verify availability. No alert sent.")

    save_status(current)


if __name__ == "__main__":
    main()
