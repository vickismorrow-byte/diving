import os
import sys
import time
import json
from pathlib import Path
from datetime import datetime, timezone

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import (
    WebDriverException,
    TimeoutException,
    StaleElementReferenceException,
    NoSuchFrameException,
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

INITIAL_NO_REFRESH_SECONDS = 120
REFRESH_INTERVAL = 90

DIAGNOSTICS_DIR = Path("streamlit_diagnostics")

APP_IFRAME_SELECTOR = 'iframe[title="streamlitApp"]'

WAKE_PHRASES = (
    "yes, get this app back up",
    "get this app back up",
    "wake up",
    "wake this app",
    "wake the app",
    "get back up",
)

APP_SELECTORS = (
    '[data-testid="stAppViewContainer"]',
    '[data-testid="stMain"]',
    '[data-testid="stMainBlockContainer"]',
    ".stApp",
)

CONTENT_SELECTORS = (
    '[data-testid="stMarkdownContainer"]',
    '[data-testid="stMetric"]',
    '[data-testid="stDataFrame"]',
    '[data-testid="stTable"]',
    '[data-testid="stPlotlyChart"]',
    '[data-testid="stButton"]',
    '[data-testid="stSelectbox"]',
    '[data-testid="stTabs"]',
    "main h1",
    "main h2",
    "main h3",
)

AUTH_PATHS = (
    "/-/login",
    "/-/auth/",
    "/auth/app",
)

ERROR_PHRASES = (
    "application error",
    "error running app",
    "this app does not exist",
    "you do not have access",
    "you don't have access",
    "404: not found",
)

# ============================================================
# LOGGING
# ============================================================

def log(message):
    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y-%m-%d %H:%M:%S UTC"
    )

    print(f"[{timestamp}] {message}", flush=True)


# ============================================================
# BROWSER HELPERS
# ============================================================

def current_url(driver):
    try:
        return driver.current_url
    except WebDriverException:
        return ""


def page_title(driver):
    try:
        return driver.title
    except WebDriverException:
        return ""


def visible_text(driver):
    try:
        return driver.find_element(
            By.TAG_NAME, "body"
        ).text.strip()
    except WebDriverException:
        return ""


def visible_elements(driver, selector):
    try:
        return [
            element
            for element in driver.find_elements(
                By.CSS_SELECTOR,
                selector
            )
            if element.is_displayed()
        ]
    except (
        WebDriverException,
        StaleElementReferenceException,
    ):
        return []


def switch_to_outer_page(driver):
    driver.switch_to.default_content()


def switch_to_app_iframe(driver):
    """
    Switch Selenium into the actual Streamlit app iframe.

    Returns True if successful.
    """

    try:
        switch_to_outer_page(driver)

        iframes = driver.find_elements(
            By.CSS_SELECTOR,
            APP_IFRAME_SELECTOR
        )

        if not iframes:
            return False

        driver.switch_to.frame(iframes[0])
        return True

    except (
        WebDriverException,
        NoSuchFrameException,
        StaleElementReferenceException,
    ):
        try:
            switch_to_outer_page(driver)
        except WebDriverException:
            pass

        return False


# ============================================================
# WAKE-UP BUTTON
# ============================================================

def find_wake_button_in_current_frame(driver):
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
                    or button.get_attribute("aria-label")
                    or button.get_attribute("value")
                    or ""
                ).strip().lower()

                if any(
                    phrase in text
                    for phrase in WAKE_PHRASES
                ):
                    return button

            except StaleElementReferenceException:
                continue

    except WebDriverException:
        pass

    return None


def click_wake_button(driver):
    """
    Search both the outer page and the Streamlit iframe.
    """

    try:
        switch_to_outer_page(driver)

        button = find_wake_button_in_current_frame(driver)

        if button is None:
            if switch_to_app_iframe(driver):
                button = find_wake_button_in_current_frame(
                    driver
                )

        if button is None:
            return False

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

    finally:
        try:
            switch_to_outer_page(driver)
        except WebDriverException:
            pass


# ============================================================
# APPLICATION STATUS
# ============================================================

def get_app_status(driver):
    """
    Detect application status using both the outer page
    and the embedded Streamlit iframe.

    Possible results:

        ready
        sleeping
        authenticating
        loading
        error
        unknown
    """

    try:
        switch_to_outer_page(driver)

        url = current_url(driver).lower()
        outer_text = visible_text(driver).lower()

        # Authentication redirect
        if any(path in url for path in AUTH_PATHS):
            return "authenticating"

        # Outer-page wake-up button
        if find_wake_button_in_current_frame(driver):
            return "sleeping"

        # Outer-page errors
        if any(
            phrase in outer_text
            for phrase in ERROR_PHRASES
        ):
            return "error"

        # ----------------------------------------------------
        # ENTER STREAMLIT APPLICATION IFRAME
        # ----------------------------------------------------

        if not switch_to_app_iframe(driver):
            return "loading"

        iframe_text = visible_text(driver).lower()

        # Wake-up button inside iframe
        if find_wake_button_in_current_frame(driver):
            return "sleeping"

        # Error inside iframe
        if any(
            phrase in iframe_text
            for phrase in ERROR_PHRASES
        ):
            return "error"

        # ----------------------------------------------------
        # CHECK FOR ACTUAL STREAMLIT CONTENT
        # ----------------------------------------------------

        app_visible = any(
            visible_elements(driver, selector)
            for selector in APP_SELECTORS
        )

        if not app_visible:
            return "loading"

        for selector in CONTENT_SELECTORS:
            elements = visible_elements(
                driver,
                selector
            )

            for element in elements:
                try:
                    if element.text.strip():
                        return "ready"
                except StaleElementReferenceException:
                    continue

        # Fallback: meaningful content in the app's main area
        main_elements = visible_elements(
            driver,
            '[data-testid="stMain"], main'
        )

        for element in main_elements:
            try:
                if len(element.text.strip()) >= 30:
                    return "ready"
            except StaleElementReferenceException:
                continue

        return "loading"

    except WebDriverException as error:
        log(f"Status detection warning: {error}")
        return "unknown"

    finally:
        try:
            switch_to_outer_page(driver)
        except WebDriverException:
            pass


# ============================================================
# DIAGNOSTICS
# ============================================================

def save_diagnostics(driver, reason):
    DIAGNOSTICS_DIR.mkdir(
        parents=True,
        exist_ok=True
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d_%H%M%S")

    prefix = DIAGNOSTICS_DIR / f"streamlit_{timestamp}"

    try:
        switch_to_outer_page(driver)

        driver.save_screenshot(
            str(prefix) + ".png"
        )

        log("Diagnostic screenshot saved.")

    except Exception as error:
        log(f"Screenshot failed: {error}")

    try:
        switch_to_outer_page(driver)

        Path(str(prefix) + "_outer.html").write_text(
            driver.page_source,
            encoding="utf-8"
        )

        log("Outer page HTML saved.")

    except Exception as error:
        log(f"Outer HTML capture failed: {error}")

    try:
        if switch_to_app_iframe(driver):
            Path(str(prefix) + "_iframe.html").write_text(
                driver.page_source,
                encoding="utf-8"
            )

            log("Iframe HTML saved.")

    except Exception as error:
        log(f"Iframe HTML capture failed: {error}")

    finally:
        try:
            switch_to_outer_page(driver)
        except WebDriverException:
            pass

    try:
        information = {
            "timestamp": timestamp,
            "reason": reason,
            "configured_url": STREAMLIT_URL,
            "current_url": current_url(driver),
            "page_title": page_title(driver),
            "status": get_app_status(driver),
            "outer_visible_text": visible_text(driver)[:5000],
        }

        if switch_to_app_iframe(driver):
            information["iframe_visible_text"] = (
                visible_text(driver)[:5000]
            )

        Path(str(prefix) + ".json").write_text(
            json.dumps(
                information,
                indent=2
            ),
            encoding="utf-8"
        )

        log("Diagnostic JSON saved.")

    except Exception as error:
        log(f"Diagnostic JSON failed: {error}")

    finally:
        try:
            switch_to_outer_page(driver)
        except WebDriverException:
            pass


# ============================================================
# WAIT FOR STREAMLIT
# ============================================================

def wait_for_streamlit(driver):
    start = time.monotonic()
    deadline = start + WAKE_TIMEOUT

    last_refresh = start
    last_click = 0
    last_status = None
    last_url = None

    log(
        f"Waiting up to {WAKE_TIMEOUT} seconds "
        "for Streamlit to become ready..."
    )

    while time.monotonic() < deadline:
        now = time.monotonic()
        elapsed = now - start

        url = current_url(driver)
        status = get_app_status(driver)

        if url != last_url:
            log(f"Browser URL: {url}")
            last_url = url

        if status != last_status:
            log(f"Streamlit status: {status}")
            last_status = status

        if status == "ready":
            log(
                "SUCCESS: Streamlit dashboard detected "
                "inside application iframe."
            )
            return True

        if status == "sleeping":
            if now - last_click >= 15:
                if click_wake_button(driver):
                    last_click = time.monotonic()

        # Avoid premature refreshes during session setup.
        can_refresh = (
            elapsed >= INITIAL_NO_REFRESH_SECONDS
            and status not in ("authenticating", "sleeping")
            and now - last_refresh >= REFRESH_INTERVAL
        )

        if can_refresh:
            log(
                "Streamlit has not become ready. "
                "Refreshing page..."
            )

            try:
                switch_to_outer_page(driver)
                driver.refresh()

            except TimeoutException:
                log("Refresh timed out.")

            except WebDriverException as error:
                log(f"Refresh warning: {error}")

            last_refresh = time.monotonic()

        remaining = max(
            0,
            int(deadline - time.monotonic())
        )

        log(
            f"Waiting: status={status}, "
            f"elapsed={int(elapsed)}s, "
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
# KEEP SESSION ACTIVE
# ============================================================

def keep_session_active(driver):
    log(
        f"Keeping browser session active for "
        f"{ACTIVE_SECONDS} seconds..."
    )

    deadline = time.monotonic() + ACTIVE_SECONDS

    while time.monotonic() < deadline:
        status = get_app_status(driver)

        if status == "ready":
            log("Streamlit remains ready.")

        elif status == "sleeping":
            log("Streamlit returned to sleep.")
            click_wake_button(driver)

        else:
            log(
                f"WARNING: Streamlit status "
                f"during active session: {status}"
            )

        time.sleep(
            min(
                15,
                max(0, deadline - time.monotonic())
            )
        )

    final_status = get_app_status(driver)

    if final_status == "ready":
        log("SUCCESS: Streamlit remained active.")
        return True

    log(
        f"ERROR: Final Streamlit status: "
        f"{final_status}"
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

        log(f"Initial URL: {current_url(driver)}")
        log(f"Initial title: {page_title(driver)}")

        if not click_wake_button(driver):
            log(
                "No wake-up button initially detected. "
                "Checking Streamlit iframe..."
            )

        if not wait_for_streamlit(driver):
            save_diagnostics(
                driver,
                "Streamlit did not become ready."
            )
            return 1

        if not keep_session_active(driver):
            save_diagnostics(
                driver,
                "Streamlit failed final readiness check."
            )
            return 1

        log(
            "SUCCESS: Streamlit wake-up automation "
            "completed successfully."
        )

        return 0

    except Exception as error:
        log(
            f"ERROR: {type(error).__name__}: {error}"
        )

        if driver is not None:
            save_diagnostics(
                driver,
                f"Unexpected exception: {error}"
            )

        return 1

    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass

        log("Script finished.")


if __name__ == "__main__":
    sys.exit(main())
