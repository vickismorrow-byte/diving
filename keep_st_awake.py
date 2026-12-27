import os
import sys
import time

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.common.exceptions import WebDriverException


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

WAKE_BUTTON = (
    By.XPATH,
    "//button[contains(., 'Yes, get this app back up')]"
)

APP_SELECTORS = [
    '[data-testid="stAppViewContainer"]',
    '[data-testid="stApp"]',
    '.stApp',
    '[data-testid="stMain"]',
]


# ============================================================
# HELPER FUNCTIONS
# ============================================================

def log(message):
    """Print messages immediately to GitHub Actions logs."""
    print(message, flush=True)


def wake_button_visible(driver):
    """Find the visible Streamlit wake-up button."""

    buttons = driver.find_elements(*WAKE_BUTTON)

    for button in buttons:
        if button.is_displayed():
            return button

    return None


def app_is_ready(driver):
    """
    Check whether Streamlit application elements are visible
    and the wake-up button is absent.
    """

    if wake_button_visible(driver):
        return False

    for selector in APP_SELECTORS:

        elements = driver.find_elements(
            By.CSS_SELECTOR,
            selector
        )

        for element in elements:
            if element.is_displayed():
                return True

    return False


def save_failure_screenshot(driver):
    """Save screenshot for GitHub Actions debugging."""

    try:
        driver.save_screenshot("streamlit_failure.png")
        log("Failure screenshot saved.")

    except Exception as error:
        log(f"Could not save screenshot: {error}")


# ============================================================
# MAIN AUTOMATION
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

        driver = webdriver.Chrome(options=options)

        driver.set_page_load_timeout(60)

        log(f"Opening: {STREAMLIT_URL}")

        driver.get(STREAMLIT_URL)

        log("Page opened successfully.")

        # ----------------------------------------------------
        # INITIAL WAKE-UP CHECK
        # ----------------------------------------------------

        button = wake_button_visible(driver)

        if button:

            log("Wake-up button detected.")

            button.click()

            log("Wake-up button clicked.")

        else:

            log("No wake-up button initially detected.")

        # ----------------------------------------------------
        # WAIT FOR APPLICATION
        # ----------------------------------------------------

        log(
            f"Waiting up to {WAKE_TIMEOUT} seconds "
            "for Streamlit to become ready..."
        )

        deadline = time.monotonic() + WAKE_TIMEOUT

        ready = False
        last_click = 0

        while time.monotonic() < deadline:

            if app_is_ready(driver):

                ready = True
                break

            button = wake_button_visible(driver)

            if button:

                if time.monotonic() - last_click >= 15:

                    log("Wake-up button visible. Clicking...")

                    try:

                        button.click()

                        log("Wake-up button clicked successfully.")

                        last_click = time.monotonic()

                    except WebDriverException as error:

                        log(f"Wake-up click failed: {error}")

            time.sleep(CHECK_INTERVAL)

        # ----------------------------------------------------
        # HANDLE FAILED WAKE-UP
        # ----------------------------------------------------

        if not ready:

            log("ERROR: Streamlit did not become ready.")

            save_failure_screenshot(driver)

            return 1

        log("SUCCESS: Streamlit application detected.")

        # ----------------------------------------------------
        # KEEP SESSION ACTIVE
        # ----------------------------------------------------

        log(
            f"Keeping browser session open "
            f"for {ACTIVE_SECONDS} seconds..."
        )

        time.sleep(ACTIVE_SECONDS)

        # ----------------------------------------------------
        # FINAL VERIFICATION
        # ----------------------------------------------------

        if not app_is_ready(driver):

            log("ERROR: Application is no longer showing as ready.")

            save_failure_screenshot(driver)

            return 1

        log("SUCCESS: Streamlit remained loaded during this session.")

        log("Wake-up automation completed successfully.")

        return 0

    except Exception as error:

        log(f"ERROR: {type(error).__name__}: {error}")

        if driver:
            save_failure_screenshot(driver)

        return 1

    finally:

        if driver:
            driver.quit()

        log("Script finished.")


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    sys.exit(main())
