# 🎯 Entry Recommendation Service

> **שירות חכם להמלצת משתתפים לאירועים מבוסס מוני התנהגות (Feature Counters), סיווג אירועים ו-AI Scorer.**  
> פרויקט המיישם עקרונות מתקדמים בהנדסת AI, ארכיטקטורת Multi-Tenant, אבטחה ודירוג מבוסס נתונים (Grounded AI).

---

## 📌 סקירה כללית

השירות משתלב עם מערכת ניהול הכניסות הקיימת (`tishrei-entry-backend`) ומספק המלצות מדויקות של משתתפים לאירועים חדשים.
התהליך מתבסס על ארכיטקטורת **Feature & Bucket Counters** ישירה ב-MongoDB:

1. **סיווג אירועים חכם (LLM Event Categorization):** סיווג אוטומטי של אירוע לקטגוריה (טקסונומיה מותאמת לפי ארגון/ברירת מחדל) ומיפוי ל-Time Bucket (שעות בוקר, צהריים, ערב וכו').
2. **מוני התנהגות במסמך המשתתף (Behavioral Counters):** מעקב ועדכון ישיר של נוכחות לפי קטגוריות וטווחי זמנים (`stats.categories` ו-`stats.time_buckets`) ב-MongoDB ללא צורך במאגר וקטורי כבד.
3. **שליפת מועמדים ישירה (Mongo Candidate Retrieval):** שליפה יעילה של משתתפים בעלי התאמה גבוהה על פי היסטוריית הנוכחות והמונים שלהם.
4. **דירוג ונימוק מבוסס AI (Grounded AI Scorer):** שימוש ב-LLM (למשל Gemini / OpenAI / Ollama) לדירוג Top-K המועמדים ומתן נימוק מבוסס נתונים בעברית (מדוע המשתתף מתאים לאירוע).

---

## 📐 ארכיטקטורה

```text
[ Existing Backend (MongoDB) ]
            │
            ▼ (כניסה חדשה לאירוע / Backfill)
[ Profile Engine ] ──> עדכון מונים ב-MongoDB ($inc)
                                │
[ New Event ]                   │
      │                         │
      ▼                         │
[ Event Classifier (LLM) ]      │
(קטגוריה + Time Bucket)          │
      │                         │
      ▼                         │
[ Mongo Candidate Retrieval ] ◄─┘ (שאילתת מונים והתאמה)
      │
      ▼ (Top-K Candidates)
[ AI Scorer / Reasoner (LLM) ] ──> ציון (0-100) + נימוק מבוסס נתונים בעברית
      │
      ▼
[ Recommendation Response ]
```

---

## 🗺️ מפת התקדמות (Vertical Slices)

| Slice | תיאור | סטטוס |
|---|---|:---:|
| **Master Plan** | תוכנית על וארכיטקטורה מבוססת Feature Counters | ✅ הושלם |
| **Slice 1** | חוזי נתונים (Pydantic Models) ומודל מסמך משתתף | ✅ הושלם |
| **Slice 2** | סיווג אירועים חכם (Event Classifier) + טקסונומיה ו-Time Buckets | ✅ הושלם |
| **Slice 3** | מנוע פרופילים ומונים (Profile Counters & Backfill) | ✅ הושלם |
| **Slice 4** | שליפת מועמדים מונחית מונים מ-MongoDB (Candidate Retrieval) | ✅ הושלם |
| **Slice 5** | מנוע דירוג ונימוק AI Scorer (PCTCO Prompts בעברית) | ✅ הושלם |
| **Slice 6** | שירות המלצות מלא + FastAPI Endpoints, אימות JWT ובדיקות | ✅ הושלם |

---

## 🚀 הרצה מקומית ובדיקות

### 1. התקנת תלויות
```bash
cd entry-recommendation-service
pip install -r requirements.txt
```

### 2. הגדרת משתני סביבה (.env)
```env
MONGODB_URI=mongodb://localhost:27017
DB_NAME=tishrei_entry_db
LLM_PROVIDER=gemini        # אפשרויות: gemini / openai / ollama / mock
GEMINI_API_KEY=your_key_here
JWT_SECRET=your_jwt_secret # תואם ל-backend
```

### 3. הפעלת השרת
```bash
uvicorn app.main:app --reload --port 8001
```
- **תיעוד Swagger אינטראקטיבי:** `http://localhost:8001/docs`
- **בדיקת בריאות:** `http://localhost:8001/health`

---

## 📋 תיעוד ומסמכי פיתוח
כל תוכניות הפיתוח המפורטות לכל שלב מנוהלות תחת התיקייה:
[`plans/`](./plans/)
- [`plan.md`](./plans/plan.md) — תוכנית העל הראשית (Feature Counters Architecture).
- מסמכי הסלייסים המפורטים: `slice-1` עד `slice-6`.
