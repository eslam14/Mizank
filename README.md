# ميزانك — تطبيق أندرويد

التطبيق بيفتح موقع ميزانك (https://mizank.it-plus.site) جوّه تطبيق أندرويد (Capacitor)، فأي تحديث للموقع بيظهر في التطبيق من غير ما تبني APK تاني.

- البناء تلقائي بـ GitHub Actions (`.github/workflows/android.yml`) عند أي push أو من Actions ← Run workflow.
- الـAPK بيتنشر في **Releases** باسم `Mizanik.apk`.
- الكاميرا شغالة، والطباعة (A4 / 80 مم) عن طريق شاشة طباعة أندرويد.
- لو الموقع اتنقل لدومين تاني، غيّر `server.url` في `capacitor.config.json`.
