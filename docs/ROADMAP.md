# Roadmap

Goal: photo or reference number in, price history and forecast out. Free data sources only.

| Step | What | Status |
| :--- | :--- | :--- |
| 1 | Remove daily scheduling, alerts and the dot map | done |
| 2 | Reorganize code into folders named by job | done |
| 3 | History: use sold listings already collected (done), read more reference numbers (done), add more dealers (done; web archives had too little to be worth it) | done |
| 4 | Any watch: if data is missing, fetch live through the dealers' official product search, answer in under 60 seconds, save it | done |
| 5 | Forecast 3, 6 and 12 months as ranges, shown only if it passes a test on past data | |
| 6 | Connect the watch detector: its web page shows the price chart under the identified watch | |
| 7 | Deploy on free hosting, sign requests to dealers (Web Bot Auth) before going public, collect about once a month in the cloud | |

## Decisions

- No paid data, and nothing taken from other price trackers.
- Too little data means no forecast: show what exists and say so. Rare watches may borrow the trend of similar ones, clearly labeled. Similar means same brand, model line and material, price within about 30%, and similar age. Too few matches: loosen age, then price; still too few, show no trend. Test it by hiding the history of watches that have it.
- All dial colors of a reference may be combined, labeled as mixed, with buttons to narrow down.
- Public site shows charts and links back to dealers. No dealer photos, no raw data downloads.
