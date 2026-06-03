# Render Tour — kripto tarayıcı + (opsiyonel) trader bot

## Kripto tarayıcı (bilgi amaçlı — önerilen)

Web arayüzü: **5 indikatör** (RSI, EMA, MACD, Bollinger, ADX) + **hacim** ile her **10 saniyede** en hacimli USDT çiftlerini tarar. Emir vermez; manuel borsanızdan işlem yaparsınız.

**Veri:** Binance public API — hesap / API key gerekmez.

### Öncül 5 indikatör (hızlı yükseliş avı)

| Sinyal | Ne yakalar |
|--------|------------|
| **RVOL** | Son 3 mum hacmi, 20 mum ortalamasının üstünde (patlama) |
| **OBV** | Hacim birikimi fiyattan önce (kurumsal alım izi) |
| **MFI** | Para girişi, RSI’dan önce (42–72, yükselen) |
| **Sıkışma** | Bollinger dar → genişleme + hacim |
| **MACD erken** | Histogram ivmesi / negatiften dönüş |

Listede yalnızca: **RVOL ≥ eşik** + **≥3 öncül onay** + **RSI/MFI henüz tavan değil** (geç kalma filtresi).

### Çalıştırma

```bash
cd render-tour
source .venv/bin/activate   # veya: python3 -m venv .venv && pip install -r requirements.txt
pip install -r requirements.txt
python run_scanner.py
```

Tarayıcı: **http://127.0.0.1:8787**

---

## Trader bot (otomatik al/sat — opsiyonel)

Kripto (ccxt destekli borsalar) için teknik indikatörleri okuyup, yeterli onay olduğunda otomatik alım/satım yapan Python botu.

**Varsayılan: paper (simülasyon)** — gerçek para harcamaz.

## Kurulum

```bash
cd render-tour
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## İndikatörleri özelleştir

`config/indicators.yaml` dosyasını düzenleyin:

- **rsi** — aşırı alım/satım
- **ema_cross** — hızlı/yavaş EMA kesişimi
- **macd** — momentum dönüşü
- **bollinger** — bant dokunuşu (varsayılan kapalı)

`min_confirmations: 2` → en az 2 indikatör aynı yönde sinyal vermeden işlem açılmaz.

## Çalıştırma

```bash
python run_bot.py
```

## Canlı işlem (dikkat)

`.env` içinde:

```env
TRADING_MODE=live
API_KEY=...
API_SECRET=...
```

Küçük `QUOTE_SIZE_USDT` ile başlayın. Bot finansal tavsiye değildir; kayıp riski vardır.

## Mimari

```
static/index.html       → tarayıcı UI
src/scanner.py          → 10 sn tarama döngüsü
src/market_data.py      → Binance public veri
src/metrics.py          → 5 indikatör + hacim
src/web_app.py          → FastAPI

config/indicators.yaml  → trader bot kuralları
src/indicators.py       → sinyal hesabı
src/exchange.py         → veri + emir (paper/live)
src/bot.py              → otomatik döngü
```

## Sonraki adımlar (isteğe bağlı)

- BIST / hisse için farklı veri kaynağı
- Telegram bildirimi
- Stop-loss / take-profit
- Backtest modülü
