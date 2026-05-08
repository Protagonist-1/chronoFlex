# ♟️ ChronoFlex — Adaptive AI Chess

ChronoFlex is a web-based chess application powered by a Hugging Face transformer chess model. It features **adaptive AI difficulty** that adjusts in real-time based on your play quality, two game modes (Casual & Competitive), move analysis, and a persistent player dashboard with rating tracking.

---

## 🚀 Features

- 🤖 **AI powered by `Maxlegrec/ChessBot`** (Hugging Face transformer model)
- 🎯 **Adaptive difficulty** — AI randomness adjusts based on your move quality (strong, good, weak, blunder)
- 🏆 **Competitive & Casual modes**
- 📊 **Post-game analysis** — accuracy score, move breakdown, randomness history
- 👤 **User accounts** — register, login, Google OAuth support
- 📈 **Dashboard** — rating history, game stats, past games
- ♟️ **Chessground UI** for smooth drag-and-drop gameplay

---

## 🧰 Prerequisites

Make sure you have the following installed before proceeding:

- **Python 3.9+**
- **pip**
- **MongoDB** (running locally on port `27017`)
- **Git**

---

## ⚙️ Setup & Installation

### 1. Clone the Repository

```bash
git clone https://github.com/your-username/chronoFlex.git
cd chronoFlex
```

### 2. Create a Virtual Environment

```bash
python -m venv venv
```

Activate it:

- **Windows:**
  ```bash
  venv\Scripts\activate
  ```
- **macOS/Linux:**
  ```bash
  source venv/bin/activate
  ```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

> ⚠️ The first run will **download the `Maxlegrec/ChessBot` model** from Hugging Face (~few hundred MB). Make sure you have a stable internet connection.

### 4. Configure Environment Variables

Create a `.env` file in the project root (this file is git-ignored for security):

```env
SECRET_KEY=your-secret-key-here
MONGO_URI=mongodb://localhost:27017/
MONGO_DB=chronoflex
GOOGLE_CLIENT_ID=your-google-oauth-client-id   # optional, only for Google login
```

> You can generate a strong `SECRET_KEY` with:
> ```bash
> python -c "import secrets; print(secrets.token_hex(24))"
> ```

### 5. Start MongoDB

Make sure MongoDB is running before launching the app:

- **Windows:**
  ```bash
  net start MongoDB
  ```
- **macOS/Linux:**
  ```bash
  sudo systemctl start mongod
  # or
  mongod
  ```

### 6. (Optional) Seed Initial Data

If the project includes sample/seed data:

```bash
python seed_data.py
```

### 7. Run the Application

```bash
python app.py
```

The app will start at **http://127.0.0.1:5000**


## 🧠 How Adaptive Difficulty Works

- **Casual Mode:** AI randomness starts low and increases as you make mistakes (weak moves / blunders). Strong moves roll back the randomness.
- **Competitive Mode:** AI always plays at full strength (no randomness). Rating changes are tracked after each game.
- **Check Response Logic:** If the AI is in check, randomness is temporarily reduced to ensure it plays a sound response.

---

## 🔧 Tech Stack

| Layer       | Technology                          |
|-------------|-------------------------------------|
| Backend     | Python, Flask                       |
| AI Model    | `Maxlegrec/ChessBot` (Hugging Face) |
| Chess Logic | `python-chess`                      |
| Database    | MongoDB (via PyMongo)               |
| Auth        | Flask sessions, Google OAuth        |
| Frontend    | HTML/CSS/JS, Chessground            |

---

## 📄 License

MIT License — feel free to use, modify, and distribute.
