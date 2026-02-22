import requests
import time
from datetime import datetime, timedelta
import os
from telegram import Bot
from telegram.constants import ParseMode

# ==================== НАСТРОЙКИ (заполняются в Render) ====================
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
CHAT_ID = os.getenv("CHAT_ID")
ODDS_API_KEY = os.getenv("ODDS_API_KEY")

# Тестовый режим
BANKROLL = 50000          # 50 000 рублей — тестовый банк
STAKE_PERCENT = 5.0       # Фиксированная безопасная ставка 5%
MIN_VALUE_PERCENT = 7.0

bot = Bot(token=TELEGRAM_TOKEN)
sent_matches = set()
stakes_today = []         # Для ежедневной статистики

# ==================== ТУРНИРЫ (все основные) ====================
SPORTS = [
    # Большой шлем
    "tennis_atp_aus_open_singles", "tennis_wta_aus_open_singles",
    "tennis_atp_french_open_singles", "tennis_wta_french_open_singles",
    "tennis_atp_wimbledon_singles", "tennis_wta_wimbledon_singles",
    "tennis_atp_us_open_singles", "tennis_wta_us_open_singles",

    # Masters 1000
    "tennis_atp_indian_wells", "tennis_wta_indian_wells",
    "tennis_atp_miami", "tennis_wta_miami",
    "tennis_atp_monte_carlo",
    "tennis_atp_madrid", "tennis_wta_madrid",
    "tennis_atp_rome", "tennis_wta_rome",
    "tennis_atp_cincinnati", "tennis_wta_cincinnati",
    "tennis_atp_shanghai",
    "tennis_atp_paris"
]

def fair_probabilities(prices):
    if len(prices) < 2:
        return None, None
    implied = sum(1 / p for p in prices)
    return [(1 / p) / implied for p in prices]

def get_tennis_matches():
    all_matches = []
    for sport in SPORTS:
        url = f"https://api.the-odds-api.com/v4/sports/{sport}/odds"
        params = {
            "apiKey": ODDS_API_KEY,
            "regions": "eu,us,uk,au",
            "markets": "h2h",
            "oddsFormat": "decimal",
            "dateFormat": "iso"
        }
        try:
            r = requests.get(url, params=params, timeout=15)
            if r.status_code == 200:
                data = r.json()
                all_matches.extend(data)
                print(f"✓ {len(data)} матчей из {sport}")
        except Exception as e:
            print(f"✗ Ошибка {sport}: {e}")
        time.sleep(1.1)
    return all_matches

def process_match(match):
    match_id = match.get("id")
    if match_id in sent_matches:
        return None

    home = match.get("home_team")
    away = match.get("away_team")
    commence_str = match.get("commence_time")
    if not all([home, away, commence_str]):
        return None

    commence = datetime.fromisoformat(commence_str.replace("Z", "+00:00"))
    minutes_to_start = (commence - datetime.utcnow()).total_seconds() / 60

    # Сигнал только за 15-25 минут до начала матча
    if not (15 < minutes_to_start < 25):
        return None

    # Расчёт value
    bookmakers = match.get("bookmakers", [])
    if len(bookmakers) < 2:
        return None

    home_prices = [o["price"] for b in bookmakers for o in b.get("markets", [{}])[0].get("outcomes", []) if o.get("name") == home]
    away_prices = [o["price"] for b in bookmakers for o in b.get("markets", [{}])[0].get("outcomes", []) if o.get("name") == away]

    if len(home_prices) < 2 or len(away_prices) < 2:
        return None

    best_home = max(home_prices)
    best_away = max(away_prices)

    fair_home, fair_away = fair_probabilities([best_home, best_away])
    if not fair_home:
        return None

    value_home = (fair_home * best_home - 1) * 100
    value_away = (fair_away * best_away - 1) * 100

    if value_home >= MIN_VALUE_PERCENT:
        player = home
        odds = best_home
        value = value_home
    elif value_away >= MIN_VALUE_PERCENT:
        player = away
        odds = best_away
        value = value_away
    else:
        return None

    stake = BANKROLL * (STAKE_PERCENT / 100)

    sent_matches.add(match_id)
    stakes_today.append({
        'match': f"{home} vs {away}",
        'player': player,
        'odds': odds,
        'stake': stake,
        'outcome': None
    })

    text = f"""
🎾 **ВАЛУЙНЫЙ СИГНАЛ** (+{value:.1f}%) — ТЕСТ

{home} vs {away}
⏰ {commence.strftime('%d.%m %H:%M')} CET (через ~20 мин)

Ставим на **{player}**
Кэф: **{odds:.2f}**

Ставка: **{stake:.0f} руб** (5% банка)

ТЕСТ — не ставить реально!
    """.strip()

    return text

def daily_summary():
    now_cet = datetime.utcnow() + timedelta(hours=1)
    text = f"📊 ИТОГИ ДНЯ ({now_cet.strftime('%d.%m.%Y')} CET)\n\n"

    if not stakes_today:
        text += "Сегодня сигналов не было."
    else:
        total_stake = sum(s['stake'] for s in stakes_today)
        text += f"Всего сигналов: {len(stakes_today)}\n"
        text += f"Общая сумма ставок: {total_stake:.0f} руб\n"
        text += "\nСписок сигналов:\n"
        for s in stakes_today:
            text += f"• {s['player']} ({s['odds']:.2f}) — {s['stake']:.0f} руб\n"

    bot.send_message(chat_id=CHAT_ID, text=text, parse_mode=ParseMode.MARKDOWN)
    print("Отправлены итоги дня")
    stakes_today.clear()

def main():
    print("Бот запущен на Render.com — БЕТА-ТЕСТ")
    print("Проверки и уведомления в 10:00, 14:00, 18:00, 22:00 CET")
    print("Итоги дня в 23:00 CET")

    while True:
        now_cet = datetime.utcnow() + timedelta(hours=1)
        h = now_cet.hour
        m = now_cet.minute

        # 4 проверки в сутки
        if h in [10, 14, 18, 22] and m < 5:
            matches = get_tennis_matches()
            signals = 0
            for match in matches:
                msg = process_match(match)
                if msg:
                    bot.send_message(chat_id=CHAT_ID, text=msg, parse_mode=ParseMode.MARKDOWN)
                    signals += 1

            # Всегда отправляем статус
            status = f"🕒 {now_cet.strftime('%H:%M')} CET\nМатчей найдено: {len(matches)}\nСигналов: {signals}"
            if len(matches) == 0:
                status += "\n⚠️ Матчей нет — сезон на паузе."
            bot.send_message(chat_id=CHAT_ID, text=status)

        # Итоги дня в 23:00
        if h == 23 and m < 5:
            daily_summary()

        time.sleep(300)  # 5 минут

if __name__ == "__main__":
    main()
