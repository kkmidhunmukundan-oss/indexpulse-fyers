import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fyers_apiv3 import fyersModel

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

CLIENT_ID = os.getenv("FYERS_CLIENT_ID", "")
SECRET_KEY = os.getenv("FYERS_SECRET_KEY", "")
REDIRECT_URI = os.getenv("FYERS_REDIRECT_URI", "")
ACCESS_TOKEN = ""

def get_fyers():
    return fyersModel.FyersModel(
        client_id=CLIENT_ID, token=ACCESS_TOKEN, is_async=False, log_path=""
    )

@app.get("/health")
def health():
    return {"status": "ok", "authenticated": bool(ACCESS_TOKEN)}

@app.get("/auth/login")
def login():
    session = fyersModel.SessionModel(
        client_id=CLIENT_ID,
        secret_key=SECRET_KEY,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        grant_type="authorization_code",
    )
    return {"login_url": session.generate_authcode()}

@app.get("/auth/callback")
def callback(auth_code: str = ""):
    global ACCESS_TOKEN
    session = fyersModel.SessionModel(
        client_id=CLIENT_ID,
        secret_key=SECRET_KEY,
        redirect_uri=REDIRECT_URI,
        response_type="code",
        grant_type="authorization_code",
    )
    session.set_token(auth_code)
    resp = session.generate_token()
    ACCESS_TOKEN = resp.get("access_token", "")
    return {"status": "authenticated" if ACCESS_TOKEN else "failed", "detail": resp}

@app.get("/api/option-ltp")
def option_ltp(symbols: str):
    if not ACCESS_TOKEN:
        return {"error": "Not authenticated"}
    fyers = get_fyers()
    res = fyers.quotes(data={"symbols": symbols})
    prices = {}
    for item in res.get("d", []):
        v = item.get("v", {})
        prices[item.get("n")] = v.get("lp", 0)
    return {"prices": prices}

@app.get("/api/market")
def market(symbol: str = "NIFTY"):
    if not ACCESS_TOKEN:
        return {"error": "Not authenticated"}
    fyers = get_fyers()
    idx_sym = "NSE:NIFTY50-INDEX" if symbol == "NIFTY" else "NSE:NIFTYBANK-INDEX"
    q = fyers.quotes(data={"symbols": f"{idx_sym},NSE:INDIAVIX-INDEX"})
    spot, chg, vix = 0, 0, 14.0
    for item in q.get("d", []):
        v = item.get("v", {})
        if item.get("n") == idx_sym:
            spot = v.get("lp", 0)
            chg = v.get("chp", 0)
        elif "INDIAVIX" in item.get("n", ""):
            vix = v.get("lp", 14.0)

    oc = fyers.optionchain(data={"symbol": idx_sym, "strikecount": 6, "timestamp": ""})
    chain_raw = oc.get("data", {}).get("optionsChain", [])
    strikes_map = {}
    call_oi, put_oi = 0, 0
    for row in chain_raw:
        st = row.get("strike_price")
        if not st or st <= 0:
            continue
        strikes_map.setdefault(st, {"strike": st})
        if row.get("option_type") == "CE":
            call_oi += row.get("oi", 0)
            strikes_map[st].update({
                "ceSymbol": row.get("symbol", ""),
                "ceLtp": row.get("ltp", 0),
                "ceOi": row.get("oi", 0),
                "ceIv": row.get("iv", 0),
                "ceDelta": row.get("delta", 0.5),
            })
        elif row.get("option_type") == "PE":
            put_oi += row.get("oi", 0)
            strikes_map[st].update({
                "peSymbol": row.get("symbol", ""),
                "peLtp": row.get("ltp", 0),
                "peOi": row.get("oi", 0),
                "peIv": row.get("iv", 0),
                "peDelta": row.get("delta", -0.5),
            })

    chain = sorted(strikes_map.values(), key=lambda x: x["strike"])
    pcr = round(put_oi / call_oi, 2) if call_oi else 1.0
    max_ce = max(chain, key=lambda x: x.get("ceOi", 0), default={}).get("strike", spot)
    max_pe = max(chain, key=lambda x: x.get("peOi", 0), default={}).get("strike", spot)

    return {
        "spot": spot,
        "spotChangePct": chg,
        "vix": vix,
        "pcr": pcr,
        "callOi": call_oi,
        "putOi": put_oi,
        "maxCallOiStrike": max_ce,
        "maxPutOiStrike": max_pe,
        "indicators": {
            "rsi": 54.0,
            "ema9": spot,
            "ema21": spot,
            "supertrend": "Bullish" if chg >= 0 else "Bearish",
            "macd": "Positive" if chg >= 0 else "Negative",
            "vwapBias": "Above VWAP" if chg >= 0 else "Below VWAP",
            "condition": "Trending Up" if chg > 0.35 else ("Trending Down" if chg < -0.35 else "Rangebound"),
        },
        "optionChain": chain,
        "news":
      [],
    }
