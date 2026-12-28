import os
import sys
import time
import json
from datetime import datetime, timezone
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import (
    WebDriverException,
    TimeoutException,
    StaleElementReferenceException,
)

# ============================================================
# CONFIGURATION
# ============================================================

STREAMLIT_URL = os.getenv(
    "STREAMLIT_URL",
    "https://huskie-analytics.streamlit.app/"
)

WAKE_TIMEOUT = 360
ACTIVE_SECONDS = 120
CHECK_INTERVAL = 5
REFRESH_INTERVAL = 45

DIAGNOSTICS_DIR = Path("streamlit_diagnostics")

WAKE_PHRASES = [
    "yes, get this app back up",
    "get this app back up",
    "wake up",
    "wake this app",
    "wake the app",
    "yes, wake",
]

APP_SELECTORS = [
    '[data-testid="stAppViewContainer"]',
    '[data-testid="stApp"]',
    '.stApp',
    '[data-testid="stMain"]',
    '[data-testid="stMainBlockContainer"]',
]

CONTENT_SELECTORS = [
    '[data-testid="stMarkdownContainer"]',
    '[data-testid="stMetric"]',
    '[data-testid="stDataFrame"]',
    '[data-testid="stTable"]',
    '[data-testid="stPlotlyChart"]',
    '[data-testid="stButton"]',
    '[data-testid="stSidebar"]',
    'h1',
    'h2',
    'h3',
]

ERROR_PHRASES = [
    "this app has gone to sleep",
    "this app is sleeping",
    "this app is asleep",
    "this app is not running",
    "app is not running",
    "application error",
    "error running app",
    "this app does not exist",
    "this app is private",
    "you do not have access",
    "you don't have access",
    "404: not found",
]

# ============================================================
# LOGGING
# ============================================================

def log(message):
    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC")

    print(f"[{timestamp}] {message}", flush=True)


# ============================================================
# BROWSER HELPERS
# ============================================================

def get_page_text(driver):
    try:
        return driver.find_element(
            By.TAG_NAME, "body"
        ).text.lower()
    except WebDriverException:
        return ""


def get_page_title(driver):
    try:
        return driver.title
    except WebDriverException:
        return ""


def get_current_url(driver):
    try:
        return driver.current_url
    except WebDriverException:
        return ""


def find_wake_button(driver):
    """
    Find a visible Streamlit wake-up button using
    multiple possible button labels.
    """

    try:
        buttons = driver.find_elements(
            By.CSS_SELECTOR,
            "button, [role='button'], input[type='button']"
        )

        for button in buttons:
            try:
                if not button.is_displayed():
                    continue

                text = (
                    button.text
                    or button.get_attribute("value")
                    or button.get_attribute("aria-label")
                    or ""
                ).strip().lower()

                if any(
                    phrase in text
                    for phrase in WAKE_PHRASES
                ):
                    return button

            except StaleElementReferenceException:
                continue

    except WebDriverException as error:
        log(f"Button detection warning: {error}")

    return None


def click_wake_button(driver):
    """
    Click the wake-up button if present.
    """

    button = find_wake_button(driver)

    if not button:
        return False

    try:
        log("Streamlit wake-up button detected.")

        driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center'});",
            button
        )

        try:
            button.click()
        except WebDriverException:
            driver.execute_script(
                "arguments[0].click();",
                button
            )

        log("Wake-up button clicked successfully.")
        return True

    except WebDriverException as error:
        log(f"Wake-up click failed: {error}")
        return False


# ============================================================
# APPLICATION STATUS
# ============================================================

def get_app_status(driver):
    """
    Return:
        ready
        sleeping
        loading
        error
        unknown

    A visible Streamlit container alone is not
    considered sufficient evidence of readiness.
    """

    page_text = get_page_text(driver)

    if find_wake_button(driver):
        return "sleeping"

    if any(
        phrase in page_text
        for phrase in ERROR_PHRASES
    ):
        return "error"

    try:
        app_visible = False

        for selector in APP_SELECTORS:
            elements = driver.find_elements(
                By.CSS_SELECTOR,
                selector
            )

            if any(
                element.is_displayed()
                for element in elements
            ):
                app_visible = True
                break

        if app_visible:
            for selector in CONTENT_SELECTORS:
                elements = driver.find_elements(
                    By.CSS_SELECTOR,
                    selector
                )

                if any(
                    element.is_displayed()
                    for element in elements
                ):
                    return "ready"

            # Some Streamlit apps render content through
            # custom components or other elements.
            #
            # Require meaningful visible text rather than
            # accepting an empty Streamlit shell.

            main_elements = driver.find_elements(
                By.CSS_SELECTOR,
                '[data-testid="stMain"], main'
            )

            for element in main_elements:
                if element.is_displayed():
                    visible_text = element.text.strip()

                    if len(visible_text) >= 30:
                        return "ready"

            return "loading"

        if "streamlit" in get_page_title(driver).lower():
            return "loading"

        if not page_text.strip():
            return "loading"

        return "unknown"

    except WebDriverException as error:
        log(f"Status detection warning: {error}")
        return "unknown"


# ============================================================
# DIAGNOSTICS
# ============================================================

def save_diagnostics(driver, reason):
    """
    Save debugging artifacts for GitHub Actions.
    """

    DIAGNOSTICS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d_%H%M%S")

    screenshot_path = (
        DIAGNOSTICS_DIR /
        f"streamlit_failure_{timestamp}.png"
    )

    html_path = (
        DIAGNOSTICS_DIR /
        f"streamlit_failure_{timestamp}.html"
    )

    info_path = (
        DIAGNOSTICS_DIR /
        f"streamlit_failure_{timestamp}.json"
    )

    try:
        driver.save_screenshot(
            str(screenshot_path)
        )
        log(f"Screenshot saved: {screenshot_path}")

    except Exception as error:
        log(f"Screenshot failed: {error}")

    try:
        html_path.write_text(
            driver.page_source,
            encoding="utf-8"
        )
        log(f"Page HTML saved: {html_path}")

    except Exception as error:
        log(f"HTML capture failed: {error}")

    try:
        information = {
            "timestamp": timestamp,
            "reason": reason,
            "configured_url": STREAMLIT_URL,
            "current_url": get_current_url(driver),
            "page_title": get_page_title(driver),
            "status": get_app_status(driver),
            "visible_text": get_page_text(driver)[:5000],
        }

        info_path.write_text(
            json.dumps(
                information,
                indent=2
            ),
            encoding="utf-8"
        )

        log(f"Diagnostics saved: {info_path}")

    except Exception as error:
        log(f"Diagnostics capture failed: {error}")


# ============================================================
# PAGE REFRESH
# ============================================================

def refresh_page(driver):
    try:
        log("Refreshing Streamlit page...")

        driver.refresh()

        log("Page refreshed successfully.")

        return True

    except TimeoutException:
        log(
            "Page refresh timed out. "
            "Continuing to inspect browser state."
        )
        return False

    except WebDriverException as error:
        log(f"Page refresh failed: {error}")
        return False


# ============================================================
# WAIT FOR STREAMLIT
# ============================================================

def wait_for_streamlit(driver):
    """
    Wait for Streamlit to load, clicking wake-up
    buttons and refreshing stalled pages.
    """

    log(
        f"Waiting up to {WAKE_TIMEOUT} seconds "
        "for Streamlit to become ready..."
    )

    deadline = time.monotonic() + WAKE_TIMEOUT

    last_refresh = time.monotonic()
    last_click = 0
    last_status = None

    while time.monotonic() < deadline:

        status = get_app_status(driver)

        if status != last_status:
            log(f"Streamlit status: {status}")
            last_status = status

        if status == "ready":
            log("SUCCESS: Streamlit application detected.")
            return True

        if status == "sleeping":
            now = time.monotonic()

            if now - last_click >= 15:
                if click_wake_button(driver):
                    last_click = now

        if status == "error":
            log(
                "WARNING: Streamlit is displaying "
                "an error or unavailable page."
            )

        now = time.monotonic()

        if now - last_refresh >= REFRESH_INTERVAL:
            refresh_page(driver)
            last_refresh = time.monotonic()

        remaining = max(
            0,
            int(deadline - time.monotonic())
        )

        log(
            f"Waiting for application. "
            f"Status={status}, "
            f"remaining={remaining}s"
        )

        time.sleep(
            min(
                CHECK_INTERVAL,
                max(0, deadline - time.monotonic())
            )
        )

    log("ERROR: Streamlit did not become ready.")

    return False


# ============================================================
# KEEP APPLICATION ACTIVE
# ============================================================

def keep_session_active(driver):
    """
    Keep the browser session alive and periodically
    verify that Streamlit remains available.
    """

    log(
        f"Keeping browser session active for "
        f"{ACTIVE_SECONDS} seconds..."
    )

    deadline = time.monotonic() + ACTIVE_SECONDS

    while time.monotonic() < deadline:

        status = get_app_status(driver)

        if status == "sleeping":
            log("Application returned to sleep.")

            if click_wake_button(driver):
                time.sleep(CHECK_INTERVAL)

        elif status == "error":
            log(
                "WARNING: Application displayed "
                "an error during active session."
            )

        elif status == "ready":
            log("Application remains active.")

        time.sleep(
            min(
                15,
                max(0, deadline - time.monotonic())
            )
        )

    final_status = get_app_status(driver)

    if final_status == "ready":
        log(
            "SUCCESS: Streamlit remained loaded "
            "during the active session."
        )
        return True

    log(
        "ERROR: Application was not ready "
        f"at final verification. Status={final_status}"
    )

    return False


# ============================================================
# MAIN
# ============================================================

def main():

    options = Options()

    options.add_argument("--headless=new")
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--disable-gpu")
    options.add_argument("--window-size=1920,1080")

    driver = None

    try:
        log("Starting Streamlit wake-up automation...")

        driver = webdriver.Chrome(
            options=options
        )

        driver.set_page_load_timeout(60)

        log(f"Opening: {STREAMLIT_URL}")

        try:
            driver.get(STREAMLIT_URL)

        except TimeoutException:
            log(
                "Initial page load timed out. "
                "Continuing with browser inspection."
            )

        log(
            f"Current browser URL: "
            f"{get_current_url(driver)}"
        )

        log(
            f"Page title: "
            f"{get_page_title(driver)}"
        )

        # ----------------------------------------------------
        # INITIAL WAKE-UP CHECK
        # ----------------------------------------------------

        if not click_wake_button(driver):
            log(
                "No wake-up button initially detected. "
                "Checking application status..."
            )

        # ----------------------------------------------------
        # WAIT FOR APPLICATION
        # ----------------------------------------------------

        ready = wait_for_streamlit(driver)

        if not ready:
            save_diagnostics(
                driver,
                "Application did not become ready "
                "within timeout."
            )
            return 1

        # ----------------------------------------------------
        # KEEP SESSION ACTIVE
        # ----------------------------------------------------

        active = keep_session_active(driver)

        if not active:
            save_diagnostics(
                driver,
                "Application failed final readiness check."
            )
            return 1

        log(
            "SUCCESS: Streamlit wake-up automation "
            "completed successfully."
        )

        return 0

    except Exception as error:

        log(
            f"ERROR: "
            f"{type(error).__name__}: {error}"
        )

        if driver:
            save_diagnostics(
                driver,
                f"Unexpected exception: {error}"
            )

        return 1

    finally:

        if driver:
            try:
                driver.quit()
            except Exception:
                pass

        log("Script finished.")


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    sys.exit(main())
