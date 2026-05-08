from flask import Flask, render_template, request, session, redirect, url_for, jsonify, make_response
import chess
import torch
from transformers import AutoModel
import random
import os
from dotenv import load_dotenv
load_dotenv()

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "chrono-flex-secret-2024")

# ── Session never persists across browser closes ──────────────────────────────
# This ensures server-side the session cookie is session-only (no max_age).
# The JS beacon on tab close gives us the explicit /tab-close call for cleanup.
app.config["SESSION_PERMANENT"] = False

# ── Register blueprints 
from auth import auth_bp
from dashboard import dashboard_bp
app.register_blueprint(auth_bp)
app.register_blueprint(dashboard_bp)

# ── Auth guard helper ──
def _require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))
    return None

randomness_history = []
move_history       = []
player_mistakes    = 0
difficulty         = "easy"
mode               = "casual"
current_randomness = 0.20

# ── Per-game stats for post-game analysis ─────────────────
game_stats = {
    "strong_moves":    0,
    "good_moves":      0,
    "weak_moves":      0,
    "blunders":        0,
    "checks_given":    0,
    "start_randomness": 0.20,
    "peak_randomness":  0.20,
    "end_randomness":   0.20,
}

DIFFICULTY_RANGES = {
    "easy":   (0.20, 0.50),
    "medium": (0.05, 0.20),
    "hard":   (0.00, 0.05)
}

PIECE_VALUES = {
    chess.PAWN:   1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK:   5,
    chess.QUEEN:  9
}

PIECE_NAMES = {
    chess.PAWN:   "Pawn",
    chess.KNIGHT: "Knight",
    chess.BISHOP: "Bishop",
    chess.ROOK:   "Rook",
    chess.QUEEN:  "Queen"
}

board = chess.Board()

model = AutoModel.from_pretrained(
    "Maxlegrec/ChessBot",
    trust_remote_code=True
)
device = "cuda" if torch.cuda.is_available() else "cpu"
model  = model.to(device)
model.eval()


# ════════════════════════════════════════════════════════════
#  FEATURE 1 — PLAYER SKILL BASED ADAPTIVE DIFFICULTY
# ════════════════════════════════════════════════════════════

def _material_score(b, color):
    total = 0
    for piece_type, value in PIECE_VALUES.items():
        total += len(b.pieces(piece_type, color)) * value
    return total


def _is_piece_hanging(board_after_move, color):
    opponent   = not color
    worst_hang = 0
    for piece_type in [chess.QUEEN, chess.ROOK, chess.BISHOP,
                       chess.KNIGHT, chess.PAWN]:
        for sq in board_after_move.pieces(piece_type, color):
            if (board_after_move.is_attacked_by(opponent, sq) and
                    not board_after_move.is_attacked_by(color, sq)):
                worst_hang = max(worst_hang, PIECE_VALUES[piece_type])
    return worst_hang


def evaluate_player_move_quality(board_before_user_move, user_move_uci):
    fen_before   = board_before_user_move.fen()
    player_color = board_before_user_move.turn

    try:
        ai_best = model.get_move_from_fen_no_thinking(fen_before, T=0, device=device)
    except Exception:
        ai_best = None

    if ai_best and user_move_uci == ai_best:
        return "strong"

    board_after_user = board_before_user_move.copy()
    try:
        board_after_user.push(chess.Move.from_uci(user_move_uci))
    except Exception:
        return "weak"

    material_before     = _material_score(board_before_user_move, player_color)
    material_after_user = _material_score(board_after_user, player_color)
    immediate_loss      = material_before - material_after_user
    hanging_value       = _is_piece_hanging(board_after_user, player_color)

    max_recapture_loss = 0
    if not board_after_user.is_game_over():
        for opp_move in board_after_user.legal_moves:
            board_after_opp = board_after_user.copy()
            board_after_opp.push(opp_move)
            loss = (_material_score(board_after_user, player_color)
                    - _material_score(board_after_opp, player_color))
            if loss > max_recapture_loss:
                max_recapture_loss = loss

    net_loss = max(immediate_loss, hanging_value, max_recapture_loss)

    print(f"  [Eval] immediate={immediate_loss}  "
          f"hanging={hanging_value}  recapture={max_recapture_loss}  "
          f"net={net_loss}")

    if net_loss == 0:
        return "good"
    elif net_loss < 3:
        return "weak"
    else:
        return "blunder"


def adjust_randomness_from_player_skill(move_quality):
    global current_randomness, difficulty, randomness_history, game_stats

    min_r, max_r = DIFFICULTY_RANGES[difficulty]

    print(f"  Move Quality    : {move_quality.upper()}")

    if move_quality == "strong":
        game_stats["strong_moves"] += 1
    elif move_quality == "good":
        game_stats["good_moves"] += 1
    elif move_quality == "weak":
        game_stats["weak_moves"] += 1
    elif move_quality == "blunder":
        game_stats["blunders"] += 1

    if move_quality == "strong":
        if randomness_history:
            rollback = randomness_history.pop()
            old = current_randomness
            current_randomness = max(min_r, current_randomness - rollback)
            print(f"  Rollback        : -{rollback:.3f}")
            print(f"  New Randomness  : {old:.3f} → {current_randomness:.3f}")
        else:
            print(f"  New Randomness  : {current_randomness:.3f}")
    elif move_quality == "good":
        print(f"  New Randomness  : {current_randomness:.3f}")
    else:
        delta = {"weak": 0.02, "blunder": 0.05}.get(move_quality, 0.0)
        if delta > 0:
            old = current_randomness
            current_randomness = min(max_r, current_randomness + delta)
            actual_added = current_randomness - old
            if actual_added > 0:
                randomness_history.append(actual_added)
            print(f"  Added           : +{actual_added:.3f}")
            print(f"  New Randomness  : {old:.3f} → {current_randomness:.3f}")

    if current_randomness > game_stats["peak_randomness"]:
        game_stats["peak_randomness"] = current_randomness

    game_stats["end_randomness"] = current_randomness


# ════════════════════════════════════════════════════════════
#  FEATURE 2 — TACTICAL SAFETY FILTER + CHECK RESPONSE
# ════════════════════════════════════════════════════════════

def is_major_piece_hanging(board_after_move, color_that_just_moved):
    opponent = not color_that_just_moved
    for piece_type in [chess.QUEEN, chess.ROOK]:
        for sq in board_after_move.pieces(piece_type, color_that_just_moved):
            if (board_after_move.is_attacked_by(opponent, sq) and
                    not board_after_move.is_attacked_by(color_that_just_moved, sq)):
                return True
    return False


def is_random_move_safe(board_current, random_move_uci):
    try:
        sim_board = board_current.copy()
        move_obj  = chess.Move.from_uci(random_move_uci)
        if move_obj not in sim_board.legal_moves:
            return False
        ai_color = sim_board.turn
        sim_board.push(move_obj)
        if is_major_piece_hanging(sim_board, ai_color):
            return False
        for opp_move in sim_board.legal_moves:
            test_board = sim_board.copy()
            test_board.push(opp_move)
            if test_board.is_checkmate():
                return False
        return True
    except Exception:
        return False


def apply_check_response_logic(board_current, randomness):
    global current_randomness, randomness_history, difficulty

    if board_current.is_check():
        if randomness_history:
            rollback = randomness_history.pop()
            old = current_randomness
            min_r, _ = DIFFICULTY_RANGES[difficulty]
            current_randomness = max(min_r, current_randomness - rollback)
            print(f"  ⚠ AI in CHECK — rollback: {old:.3f} → {current_randomness:.3f}")
        return current_randomness
    return randomness


# ════════════════════════════════════════════════════════════
#  CORE HELPERS
# ════════════════════════════════════════════════════════════

def compute_adaptive_randomness(diff, mistakes):
    global mode
    min_r, max_r = DIFFICULTY_RANGES[diff]
    if mode == "casual":
        shift = min(mistakes * 0.02, max_r - min_r)
        return min_r + shift
    elif mode == "competitive":
        shift = min(mistakes * 0.03, max_r - min_r)
        return max(0.01, max_r - shift)
    return min_r


def apply_difficulty(candidate_move, board_current):
    global mode

    if mode == "competitive":
        return candidate_move

    randomness = current_randomness
    randomness = apply_check_response_logic(board_current, randomness)
    is_random  = random.random() < randomness

    print(f"  Mode        : {mode.capitalize()}")
    print(f"  Difficulty  : {difficulty.capitalize()}")
    print(f"  Randomness  : {randomness:.3f}")
    print(f"  AI Move     : {'Random (pending safety)' if is_random else 'Model'}")
    print("-" * 35)

    if not is_random:
        return candidate_move

    legal_moves = [m.uci() for m in board_current.legal_moves]
    if not legal_moves:
        return candidate_move

    random.shuffle(legal_moves)
    for rand_move in legal_moves:
        if is_random_move_safe(board_current, rand_move):
            print(f"  Random Move : {rand_move} ✓ (passed safety filter)")
            return rand_move

    print("  All random moves unsafe → falling back to model move")
    return candidate_move


def detect_player_mistake(board_before, board_after, player_color):
    color        = chess.WHITE if player_color == "white" else chess.BLACK
    loss         = 0
    loss_details = []
    for piece_type, value in PIECE_VALUES.items():
        before = len(board_before.pieces(piece_type, color))
        after  = len(board_after.pieces(piece_type, color))
        lost   = before - after
        if lost > 0:
            pts = lost * value
            loss += pts
            loss_details.append(
                f"{PIECE_NAMES[piece_type]} x{lost} (−{pts}pt{'s' if pts > 1 else ''})"
            )
    return loss, loss_details


def get_game_status(b):
    return {
        "in_check":  b.is_check(),
        "checkmate": b.is_checkmate(),
        "stalemate": b.is_stalemate(),
        "turn":      "white" if b.turn else "black"
    }


def get_legal_dests(b):
    dests = {}
    for move in b.legal_moves:
        frm = chess.square_name(move.from_square)
        to  = chess.square_name(move.to_square)
        dests.setdefault(frm, []).append(to)
    return dests


def build_analysis_payload(reason="checkmate"):
    total_moves   = len(move_history)
    player_moves  = game_stats["strong_moves"] + game_stats["good_moves"] + \
                    game_stats["weak_moves"] + game_stats["blunders"]

    if player_moves > 0:
        score = (
            game_stats["strong_moves"] * 1.0 +
            game_stats["good_moves"]   * 0.75 +
            game_stats["weak_moves"]   * 0.4  +
            game_stats["blunders"]     * 0.0
        )
        accuracy = round((score / player_moves) * 100)
    else:
        accuracy = 0

    return {
        "reason":       reason,
        "total_moves":  total_moves,
        "player_side":  player_color,
        "mode":         mode,
        "difficulty":   difficulty if mode == "casual" else None,
        "strong_moves": game_stats["strong_moves"],
        "good_moves":   game_stats["good_moves"],
        "weak_moves":   game_stats["weak_moves"],
        "blunders":     game_stats["blunders"],
        "checks_given": game_stats["checks_given"],
        "total_mistakes_pts": player_mistakes,
        "accuracy":     accuracy,
        "start_randomness": round(game_stats["start_randomness"] * 100),
        "peak_randomness":  round(game_stats["peak_randomness"]  * 100),
        "end_randomness":   round(game_stats["end_randomness"]   * 100),
    }


def _auto_save(analysis: dict):
    """Save the game to MongoDB if the user is logged in."""
    user_id = session.get("user_id")
    if not user_id:
        print("[GAME SAVE] Skipped — user not logged in")
        return
    try:
        from game_save import save_game
        result = save_game(user_id, analysis)
        print(f"[GAME SAVE] OK — result={result.get('result')} "
              f"accuracy={result.get('accuracy')} "
              f"rating {result.get('rating_before')} → {result.get('rating_after')}")
        analysis.update(result)
    except Exception as e:
        import traceback
        print(f"[GAME SAVE ERROR] {e}")
        traceback.print_exc()



@app.route("/")
def home():
    """Public landing page — always accessible."""
    return render_template("home.html")


@app.route("/game")
def game():
    """Chess game page — requires login."""
    guard = _require_login()
    if guard:
        return guard
    resp = make_response(render_template("index.html"))
    resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    resp.headers["Pragma"]        = "no-cache"
    resp.headers["Expires"]       = "0"
    return resp


# ── Tab-close logout ──
# Called via navigator.sendBeacon() when the page is being unloaded.
# Since SESSION_PERMANENT = False the cookie already dies on browser close,
# but this gives an explicit server-side session clear for same-session tabs.
@app.route("/tab-close", methods=["POST"])
def tab_close():
    session.clear()
    return "", 204   # No Content — beacon doesn't read the response


@app.route("/start", methods=["POST"])
def start_game():
    guard = _require_login()
    if guard:
        return jsonify(ok=False, redirect=url_for("auth.login")), 401
    global board, player_color, player_mistakes, difficulty
    global move_history, mode, current_randomness, randomness_history, game_stats

    move_history       = []
    randomness_history = []
    player_mistakes    = 0

    data         = request.json
    player_color = data["side"]
    mode         = data.get("mode", "casual")

    if mode == "competitive":
        difficulty = "hard"
    else:
        difficulty = data.get("difficulty", "medium")

    current_randomness = DIFFICULTY_RANGES[difficulty][0]

    game_stats = {
        "strong_moves":     0,
        "good_moves":       0,
        "weak_moves":       0,
        "blunders":         0,
        "checks_given":     0,
        "start_randomness": current_randomness,
        "peak_randomness":  current_randomness,
        "end_randomness":   current_randomness,
    }

    print(f"  Mode        : {mode.capitalize()}")
    print(f"  Difficulty  : {difficulty.capitalize()}")
    print(f"  Randomness  : {current_randomness:.3f} (initial)")
    print("-" * 35)

    board = chess.Board()

    if player_color == "black":
        fen     = board.fen()
        ai_move = model.get_move_from_fen_no_thinking(fen, T=0, device=device)
        board.push(chess.Move.from_uci(ai_move))
        return {
            "fen":         board.fen(),
            "ai_move":     ai_move,
            "legal_moves": get_legal_dests(board),
            "status":      get_game_status(board)
        }

    return {
        "fen":         board.fen(),
        "legal_moves": get_legal_dests(board),
        "status":      get_game_status(board)
    }


@app.route("/move", methods=["POST"])
def receive_move():
    global player_mistakes, game_stats

    data          = request.json
    user_move_uci = data["move"]

    try:
        move = chess.Move.from_uci(user_move_uci)

        is_player_turn = (
            (board.turn == chess.WHITE and player_color == "white") or
            (board.turn == chess.BLACK and player_color == "black")
        )
        if not is_player_turn:
            return {"legal": False, "fen": board.fen()}

        board_before_user = board.copy()
        san_user          = board_before_user.san(move)

        move_quality = evaluate_player_move_quality(board_before_user, user_move_uci)
        if mode != "competitive":
            adjust_randomness_from_player_skill(move_quality)
        else:
            if move_quality == "strong":  game_stats["strong_moves"] += 1
            elif move_quality == "good":  game_stats["good_moves"]   += 1
            elif move_quality == "weak":  game_stats["weak_moves"]   += 1
            elif move_quality == "blunder": game_stats["blunders"]   += 1

        board.push(move)
        move_history.append(san_user)

        if board.is_check():
            game_stats["checks_given"] += 1

        if board.is_checkmate():
            analysis = build_analysis_payload("checkmate")
            analysis["winner"] = "player"
            _auto_save(analysis)
            return {"legal": True, "fen_after_user": board.fen(), "fen_after_ai": board.fen(),
                    "legal_moves": {}, "status": get_game_status(board),
                    "status_after_user": get_game_status(board),
                    "history": move_history, "analysis": analysis}

        if board.is_stalemate():
            analysis = build_analysis_payload("stalemate")
            analysis["winner"] = "draw"
            _auto_save(analysis)
            return {"legal": True, "fen_after_user": board.fen(), "fen_after_ai": board.fen(),
                    "legal_moves": {}, "status": get_game_status(board),
                    "status_after_user": get_game_status(board),
                    "history": move_history, "analysis": analysis}

        fen_after_user    = board.fen()
        status_after_user = get_game_status(board)

        if board.is_game_over():
            analysis = build_analysis_payload("draw")
            analysis["winner"] = "draw"
            _auto_save(analysis)
            return {"legal": True, "fen_after_user": fen_after_user, "fen_after_ai": board.fen(),
                    "legal_moves": {}, "status": get_game_status(board),
                    "status_after_user": status_after_user,
                    "history": move_history, "analysis": analysis}

        candidate_move = model.get_move_from_fen_no_thinking(
            fen_after_user, T=0, device=device
        )
        final_move = apply_difficulty(candidate_move, board)

        if final_move is None:
            legal_list = [m.uci() for m in board.legal_moves]
            if not legal_list:
                analysis = build_analysis_payload("draw")
                return {"legal": True, "fen_after_user": fen_after_user,
                        "fen_after_ai": board.fen(), "legal_moves": {},
                        "status": get_game_status(board),
                        "status_after_user": status_after_user,
                        "history": move_history, "analysis": analysis}
            final_move = random.choice(legal_list)

        ai_move_obj = chess.Move.from_uci(final_move)
        san_ai      = board.san(ai_move_obj)
        board.push(ai_move_obj)
        move_history.append(san_ai)

        move_number = len(move_history) // 2
        print(f"  ┌─────────────────────────────────────")
        print(f"  │ Move #{move_number}")
        print(f"  │  Player : {san_user:<10} ({user_move_uci})")
        print(f"  │  AI     : {san_ai:<10} ({final_move})")
        print(f"  └─────────────────────────────────────")

        mistake, loss_details = detect_player_mistake(
            board_before_user, board, player_color
        )
        if mistake > 0:
            player_mistakes += mistake
            print(f"  ⚠ Piece(s) lost     : {', '.join(loss_details)}")
            print(f"  Mistake This Move   : +{mistake} pts")
        else:
            print(f"  Mistake This Move   : +0 pts")
        print(f"  Total Mistakes      : {player_mistakes} pts")
        print("-" * 35)

        status_final = get_game_status(board)
        analysis     = None
        if board.is_checkmate():
            analysis = build_analysis_payload("checkmate")
            analysis["winner"] = "ai"
            _auto_save(analysis)
        elif board.is_stalemate():
            analysis = build_analysis_payload("stalemate")
            analysis["winner"] = "draw"
            _auto_save(analysis)
        elif board.is_game_over():
            analysis = build_analysis_payload("draw")
            analysis["winner"] = "draw"
            _auto_save(analysis)

        response = {
            "legal": True, "ai_move": final_move,
            "fen_after_user": fen_after_user, "fen_after_ai": board.fen(),
            "legal_moves": get_legal_dests(board),
            "status": status_final, "status_after_user": status_after_user,
            "history": move_history,
        }
        if analysis:
            response["analysis"] = analysis
        return response

    except Exception as e:
        print("[BACKEND ERROR]", e)
        return {"legal": False, "fen": board.fen()}


@app.route("/resign", methods=["POST"])
def resign_game():
    analysis = build_analysis_payload("resignation")
    analysis["winner"] = "ai"
    _auto_save(analysis)
    return {"ok": True, "analysis": analysis}


@app.route("/piece_info", methods=["POST"])
def piece_info():
    data   = request.json
    square = data["square"]
    try:
        sq    = chess.parse_square(square)
        piece = board.piece_at(sq)
        if piece is None:
            return {"ok": True, "piece": None}
        return {
            "ok":      True,
            "piece":   piece.piece_type,
            "is_pawn": piece.piece_type == chess.PAWN,
            "color":   "white" if piece.color == chess.WHITE else "black"
        }
    except Exception as e:
        print("[PIECE INFO ERROR]", e)
        return {"ok": False}


@app.route("/undo", methods=["POST"])
def undo_move():
    global move_history
    for _ in range(2):
        if board.move_stack:
            board.pop()
            if move_history:
                move_history.pop()
    return {
        "fen":         board.fen(),
        "legal_moves": get_legal_dests(board),
        "status":      get_game_status(board),
        "history":     move_history
    }


if __name__ == "__main__":
    app.run(debug=True)
