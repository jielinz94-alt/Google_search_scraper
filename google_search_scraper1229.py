
import pandas as pd
import time
import random
import glob
import re
from urllib.parse import urlparse
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager

def get_source_from_url(url):
    try:
        domain = urlparse(url).netloc
        return domain.replace('www.', '').split('.')[0].capitalize()
    except: return "Unknown"

def find_price_on_page(driver):
    try:
        # Give the page a moment to load dynamic price content
        time.sleep(random.uniform(3.5, 8))
        page_text = driver.find_element(By.TAG_NAME, "body").text
        
        # 1. Search for Unit Price format first: $10.00 / EACH (or EA, PK, Unit)
        unit_pattern = r'(\$\d+(?:,\d{3})*(?:\.\d{2})?)\s*(?:\/|per|each)\s*(?:EACH|EA|PK|Unit|Box|SET|CASE)?'
        unit_match = re.search(unit_pattern, page_text, re.IGNORECASE)
        if unit_match:
            return unit_match.group(1)

        # 2. Fallback: Take the very first price found on the page text
        all_prices = re.findall(r'\$\d+(?:,\d{3})*(?:\.\d{2})?', page_text)
        return all_prices[0] if all_prices else "Price Not Found"
    except: return "Price Not Found"

def scrape_google_products(driver, brand, sku):
    query = f'buy "{brand}" "{sku}"'
    driver.get(f"https://www.google.com/search?q={query}")
    results = []

    # Handle Google Consent if it pops up
    try:
        consent = WebDriverWait(driver, 2).until(
            EC.element_to_be_clickable((By.XPATH, "//button[contains(., 'Accept all') or contains(., 'Agree')]"))
        )
        consent.click()
    except: pass

    # --- STEP 1: SPONSORED ADS ---
    try:
        sponsored_units = driver.find_elements(By.CSS_SELECTOR, "div[data-testid='visual-card-carousel'], .pla-unit, .commercial-unit-desktop-top")
        for ad in sponsored_units[:5]:
            try:
                lines = [l.strip() for l in ad.text.split('\n') if l.strip()]
                
                # Filter out lines that look like discount codes or "Extra % off"
                # This ensures we pick the actual selling price
                price_line = None
                for line in lines:
                    if "$" in line and any(c.isdigit() for c in line):
                        # Skip if the line contains 'OFF', 'CODE', or '%' (common for coupons)
                        if any(x in line.upper() for x in ["OFF", "CODE", "%", "COUPON"]):
                            continue
                        price_line = line
                        break
                
                if not price_line: continue
                
                price_idx = lines.index(price_line)
                
                # Source/Vendor is usually the line right after the price
                vendor = lines[price_idx + 1] if price_idx + 1 < len(lines) else "Unknown"
                if "Sponsored" in vendor and price_idx + 2 < len(lines):
                    vendor = lines[price_idx + 2]

                # Safety: If the vendor line itself looks like a price, label it as Not Found
                if "$" in vendor: vendor = "Store Name Not Found"

                results.append({
                    "Brand": brand, "SKU": sku, "Type": "Sponsored", 
                    "Source": vendor, "Title": lines[0], "Promotion": "", 
                    "Price": price_line, "Link": ad.find_element(By.TAG_NAME, "a").get_attribute("href")
                })
            except: continue
    except: pass
        
    time.sleep(random.uniform(3.5, 7))
    
    # --- STEP 2: ORGANIC FALLBACK ---
    if len(results) < 2:
        try:
            blocks = driver.find_elements(By.CSS_SELECTOR, "div.g, div.tF2Cxc")
            for res in blocks[:5]:
                link = res.find_element(By.TAG_NAME, "a").get_attribute("href")
                
                driver.execute_script(f"window.open('{link}', '_blank');")
                driver.switch_to.window(driver.window_handles[1])
                
                price = find_price_on_page(driver)
                source = get_source_from_url(link)
                
                driver.close()
                driver.switch_to.window(driver.window_handles[0])
                
                results.append({
                    "Brand": brand, "SKU": sku, "Type": "Organic", "Source": source,
                    "Title": res.find_element(By.TAG_NAME, "h3").text, "Promotion": "", "Price": price, "Link": link
                })
        except: pass
    return results

import glob # Add this to the top of your script

if __name__ == "__main__":
    # 1. Search for all Excel files in the folder
    excel_files = glob.glob("*.xlsx")
    print(f"Files found: {excel_files}")

    options = Options()
    options.add_argument("--disable-blink-features=AutomationControlled")
    # Use the driver setup that we know works for you
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    all_data = []
    try:
        for file in excel_files:
            print(f"--- Processing File: {file} ---")
            try:
                df = pd.read_excel(file)
                # Make sure the file has the right columns
                if 'Brand' not in df.columns or 'SKU' not in df.columns:
                    print(f"Skipping {file}: Missing Brand/SKU columns")
                    continue
                    
                products = df[['Brand', 'SKU']].dropna().drop_duplicates().values.tolist()
            except Exception as e:
                print(f"Could not read {file}: {e}")
                continue

            for b, s in products:
                print(f"Searching: {b} {s}...")
                data = scrape_google_products(driver, b, s)
                
                # Sort the data by price
                data_sorted = sorted(
                    data,
                    key=lambda x: float(x["Price"].replace("$", "").replace(",", ""))
                    if x.get("Price", "").startswith("$") else float("inf")
                )
                
#                print(data_sorted)
                all_data.extend(data_sorted)
                
                # Incremental save
                pd.DataFrame(all_data).to_csv('Scraped_Results.csv', index=False)
                
    finally:
        driver.quit()
        print("Scraping complete. Results saved to Scraped_Results.csv")