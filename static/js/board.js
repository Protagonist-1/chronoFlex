import { Chessground } from "/static/chessground/chessground.min.js";

const boardElement = document.getElementById("board");

let gameStarted = false;
let gameOver    = false;
let playerColor = "white";
let pendingSide = null;
let currentFen  = "start";
let selectedDifficulty = "easy";

const toggle         = document.getElementById("sideToggle");
const buttons        = toggle.querySelectorAll(".toggle-btn");
const modal          = document.getElementById("confirm-modal");
const confirmBtn     = document.getElementById("confirm-btn");
const cancelBtn      = document.getElementById("cancel-btn");
const newGameBtn     = document.getElementById("newGameBtn");
const undoBtn        = document.getElementById("undoBtn");
const resignBtn      = document.getElementById("resignBtn");
const difficultyToggle   = document.getElementById("difficultyToggle");
const difficultyButtons  = difficultyToggle.querySelectorAll(".difficulty-btn");
const startGameBtn   = document.getElementById("startGameBtn");
const promotionModal = document.getElementById("promotion-modal");
const promoButtons   = promotionModal.querySelectorAll(".promo-btn");
const promoCancelBtn = document.getElementById("promo-cancel-btn");
const historyBox     = document.getElementById("moveHistory");

let pendingPromotionMove = null;
let lastLegalMoves       = {};


// ════════════════════════════════════════════════════════════
//  POST-GAME ANALYSIS OVERLAY — helpers
// ════════════════════════════════════════════════════════════

const analysisOverlay = document.getElementById("analysis-overlay");
const analysisCloseBtn = document.getElementById("analysisCloseBtn");

/**
 * openAnalysis(data, winner)
 *
 * data   — the `analysis` object returned by Flask
 * winner — "player" | "ai" | "draw"
 */
function openAnalysis(data, winner) {
  // ── Section 1: Result header ─────────────────────────────
  const iconEl   = document.getElementById("resultIcon");
  const titleEl  = document.getElementById("resultTitle");
  const reasonEl = document.getElementById("resultReason");

  const reasonLabels = {
    checkmate:   "by Checkmate",
    stalemate:   "by Stalemate",
    resignation: "by Resignation",
    draw:        "Draw",
  };

  if (winner === "player") {
    iconEl.textContent  = "🏆";
    titleEl.textContent = "You Won";
    titleEl.className   = "result-title win";
  } else if (winner === "ai") {
    iconEl.textContent  = "🤖";
    titleEl.textContent = "AI Won";
    titleEl.className   = "result-title loss";
  } else {
    iconEl.textContent  = "🤝";
    titleEl.textContent = "Draw";
    titleEl.className   = "result-title draw";
  }

  reasonEl.textContent = reasonLabels[data.reason] || data.reason;

  // ── Section 2: Game info ─────────────────────────────────
  document.getElementById("infoMoves").textContent =
    data.total_moves ?? "—";

  document.getElementById("infoSide").textContent =
    data.player_side
      ? data.player_side.charAt(0).toUpperCase() + data.player_side.slice(1)
      : "—";

  document.getElementById("infoMode").textContent =
    data.mode
      ? data.mode.charAt(0).toUpperCase() + data.mode.slice(1)
      : "—";

  const diffPill = document.getElementById("infoDifficultyPill");
  if (data.mode === "casual" && data.difficulty) {
    diffPill.style.display = "flex";
    document.getElementById("infoDifficulty").textContent =
      data.difficulty.charAt(0).toUpperCase() + data.difficulty.slice(1);
  } else {
    diffPill.style.display = "none";
  }

  // ── Section 3: Performance ───────────────────────────────
  document.getElementById("perfStrong").textContent   = data.strong_moves   ?? 0;
  document.getElementById("perfGood").textContent     = data.good_moves     ?? 0;
  document.getElementById("perfWeak").textContent     = data.weak_moves     ?? 0;
  document.getElementById("perfBlunders").textContent = data.blunders       ?? 0;
  document.getElementById("perfChecks").textContent   = data.checks_given   ?? 0;
  document.getElementById("perfAccuracy").textContent = (data.accuracy ?? 0) + "%";

  // Trigger accuracy bar animation (must set after overlay is visible)
  setTimeout(() => {
    document.getElementById("accuracyBar").style.width =
      (data.accuracy ?? 0) + "%";
  }, 100);

  // ── Section 4: AI Adaptation ─────────────────────────────
  const s = data.start_randomness ?? 0;
  const p = data.peak_randomness  ?? 0;
  const e = data.end_randomness   ?? 0;

  document.getElementById("adaptStart").textContent = s + "%";
  document.getElementById("adaptPeak").textContent  = p + "%";
  document.getElementById("adaptEnd").textContent   = e + "%";

  document.getElementById("adaptLabelStart").textContent = s + "%";
  document.getElementById("adaptLabelPeak").textContent  = p + "%";
  document.getElementById("adaptLabelEnd").textContent   = e + "%";

  // Animate the fill bar based on peak (50% represents the peak dot)
  setTimeout(() => {
    document.getElementById("adaptFill").style.width = "100%";
  }, 100);

  // ── Lock page scroll while overlay is open ────────────────
  document.body.style.overflow = "hidden";

  // ── Show the overlay ─────────────────────────────────────
  analysisOverlay.classList.add("visible");
}

function closeAnalysis() {
  analysisOverlay.classList.remove("visible");
  // ── Restore page scroll ──────────────────────────────────
  document.body.style.overflow = "";
}

// Close button
analysisCloseBtn.addEventListener("click", closeAnalysis);

// Click outside card to close
analysisOverlay.addEventListener("click", (e) => {
  if (e.target === analysisOverlay) closeAnalysis();
});

// ESC to close
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closeAnalysis();
});


// ════════════════════════════════════════════════════════════
//  DETERMINE WINNER from status + player side
// ════════════════════════════════════════════════════════════

function determineWinner(status) {
  if (status.checkmate) {
    // The side whose turn it IS is in checkmate → they LOST
    // status.turn = whose turn it is after the move
    if (status.turn === playerColor) {
      return "ai";     // player is in checkmate → AI wins
    } else {
      return "player"; // AI is in checkmate → player wins
    }
  }
  return "draw";
}


// ════════════════════════════════════════════════════════════
//  EXISTING HELPERS
// ════════════════════════════════════════════════════════════

window.addEventListener('beforeunload', function(e) {
  // Only warn when a game is live AND the user is leaving to an external
  // URL (not a reload, not navigating within the app).
  // - _reloadIntent is set by the pagehide script for F5/Ctrl+R
  // - We also skip the dialog on plain reloads (navigation type)
  if (!gameStarted || gameOver) return;
  if (window._reloadIntent) return;  // reload flag from pagehide block
  try {
    if (performance.getEntriesByType("navigation")[0]?.type === "reload") return;
  } catch(_) {}
  e.preventDefault();
  e.returnValue = '';
});

function renderHistory(list) {
  let html = "";
  for (let i = 0; i < list.length; i += 2) {
    const moveNo = Math.floor(i / 2) + 1;
    const white  = list[i]   || "";
    const black  = list[i+1] || "";
    const wSpan  = white ? `<span class="${white.includes('+') || white.includes('#') ? 'move-check' : 'move-normal'}">${white}</span>` : "";
    const bSpan  = black ? `<span class="${black.includes('+') || black.includes('#') ? 'move-check' : 'move-normal'}">${black}</span>` : "";
    html += `<span class="move-num">${moveNo}.</span> ${wSpan} ${bSpan}<br>`;
  }
  historyBox.innerHTML = html;
  historyBox.scrollTop = historyBox.scrollHeight;
}

async function isPawnPromotion(orig, dest) {
  const rank = dest[1];
  if (
    !(playerColor === "white" && rank === "8") &&
    !(playerColor === "black" && rank === "1")
  ) return false;

  const res = await fetch("/piece_info", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ square: orig })
  });
  const data = await res.json();
  return data.ok && data.is_pawn === true;
}

function mapDests(legalMoves) {
  return new Map(Object.entries(legalMoves).map(([k, v]) => [k, v]));
}

function lockDifficulty()   { difficultyToggle.classList.add("disabled"); }
function unlockDifficulty() { difficultyToggle.classList.remove("disabled"); }


// ════════════════════════════════════════════════════════════
//  NEW GAME BUTTON
// ════════════════════════════════════════════════════════════

newGameBtn.addEventListener("click", () => {
  gameStarted = false;
  gameOver    = false;

  closeAnalysis();
  unlockDifficulty();

  ground.set({ fen: "start", movable: { enabled: false } });
  historyBox.innerHTML = "";
  document.getElementById("game-over").style.display = "none";
  boardElement.classList.add("board-disabled");
});


// ════════════════════════════════════════════════════════════
//  START GAME BUTTON
// ════════════════════════════════════════════════════════════

startGameBtn.addEventListener("click", () => {
  if (gameStarted) return;

  gameStarted = true;
  gameOver    = false;

  lockDifficulty();
  boardElement.classList.remove("board-disabled");

  const mode = window.selectedMode || "casual";
  let difficulty = selectedDifficulty;
  if (mode === "competitive") difficulty = "hard";

  fetch("/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ side: playerColor, difficulty, mode })
  })
  .then(res => res.json())
  .then(data => {
    currentFen    = data.fen;
    lastLegalMoves = data.legal_moves;

    ground.set({
      orientation: playerColor,
      fen: currentFen,
      turnColor: playerColor,
      movable: {
        enabled: true,
        color: playerColor,
        dests: mapDests(data.legal_moves)
      }
    });

    highlightCheck(data.status, currentFen);
  });
});


// ════════════════════════════════════════════════════════════
//  RESIGN BUTTON — now calls /resign for analysis data
// ════════════════════════════════════════════════════════════

resignBtn.addEventListener("click", () => {
  if (!gameStarted || gameOver) return;

  gameStarted = false;
  gameOver    = true;

  boardElement.classList.add("board-disabled");
  ground.set({ movable: { enabled: false } });

  // Fetch analysis from backend before showing overlay
  fetch("/resign", { method: "POST" })
    .then(res => res.json())
    .then(data => {
      if (data.analysis) {
        // Resignation → AI wins
        openAnalysis(data.analysis, "ai");
      } else {
        // Fallback if backend fails
        const box = document.getElementById("game-over");
        box.innerText = "You resigned";
        box.style.display = "block";
      }
    })
    .catch(() => {
      const box = document.getElementById("game-over");
      box.innerText = "You resigned";
      box.style.display = "block";
    });
});


// ════════════════════════════════════════════════════════════
//  UNDO BUTTON
// ════════════════════════════════════════════════════════════

undoBtn.addEventListener("click", () => {
  if (!gameStarted || gameOver) return;

  fetch("/undo", { method: "POST" })
    .then(res => res.json())
    .then(data => {
      currentFen    = data.fen;
      lastLegalMoves = data.legal_moves;

      ground.set({
        fen: currentFen,
        turnColor: playerColor,
        movable: {
          enabled: true,
          color: playerColor,
          dests: mapDests(data.legal_moves)
        }
      });

      highlightCheck(data.status, currentFen);
      showGameOver(data.status);
      if (data.history) renderHistory(data.history);
    });
});


// ════════════════════════════════════════════════════════════
//  SIDE TOGGLE
// ════════════════════════════════════════════════════════════

buttons.forEach(btn => {
  btn.addEventListener("click", () => {
    const selected = btn.dataset.side;
    if (selected === playerColor) return;

    if (gameStarted) {
      pendingSide = selected;
      modal.classList.remove("hidden");
      return;
    }
    applySideChange(selected);
  });
});

function applySideChange(side) {
  playerColor = side;
  buttons.forEach(b => b.classList.remove("active"));
  document.querySelector(`.toggle-btn[data-side="${side}"]`).classList.add("active");
}

confirmBtn.addEventListener("click", () => {
  modal.classList.add("hidden");
  applySideChange(pendingSide);
  pendingSide = null;
});

cancelBtn.addEventListener("click", () => {
  modal.classList.add("hidden");
  pendingSide = null;
});


// ════════════════════════════════════════════════════════════
//  DIFFICULTY TOGGLE
// ════════════════════════════════════════════════════════════

difficultyButtons.forEach(btn => {
  btn.addEventListener("click", () => {
    if (gameStarted) return;
    const diff = btn.dataset.difficulty;
    selectedDifficulty = diff;
    difficultyButtons.forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
  });
});


// ════════════════════════════════════════════════════════════
//  CHESSGROUND INIT
// ════════════════════════════════════════════════════════════

const ground = Chessground(boardElement, {
  fen: currentFen,
  orientation: playerColor,
  turnColor: playerColor,
  movable: {
    enabled: false,
    color: playerColor,
    free: false,
    dests: new Map(),
    events: { after: onUserMove }
  }
});


// ════════════════════════════════════════════════════════════
//  GAME OVER DISPLAY (simple fallback, not used for analysis)
// ════════════════════════════════════════════════════════════

function showGameOver(status) {
  // This is now only a fallback; analysis overlay handles real game-over display
  if (!status.checkmate && !status.stalemate) return;
  gameOver = true;
  ground.set({ movable: { enabled: false } });
}

function highlightCheck(status, fen) {
  if (!status || !status.in_check) {
    ground.set({ drawable: { shapes: [] } });
    return;
  }

  const rows    = fen.split(" ")[0].split("/");
  const kingChar = status.turn === "white" ? "K" : "k";
  let kingSquare = null;

  rows.forEach((row, rankIndex) => {
    let fileIndex = 0;
    for (const c of row) {
      if (isNaN(c)) {
        if (c === kingChar) {
          kingSquare = String.fromCharCode(97 + fileIndex) + (8 - rankIndex);
        }
        fileIndex++;
      } else {
        fileIndex += parseInt(c);
      }
    }
  });

  if (kingSquare) {
    ground.set({ drawable: { shapes: [{ orig: kingSquare, brush: "red" }] } });
  }
}


// ════════════════════════════════════════════════════════════
//  ON USER MOVE
// ════════════════════════════════════════════════════════════

async function onUserMove(orig, dest) {
  if (gameOver) return;

  if (await isPawnPromotion(orig, dest)) {
    pendingPromotionMove = orig + dest;
    promotionModal.classList.remove("hidden");
    return;
  }

  const move = orig + dest;
  ground.set({ movable: { enabled: false } });

  fetch("/move", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ move })
  })
  .then(res => res.json())
  .then(data => {
    if (!data.legal) {
      ground.set({ fen: currentFen, movable: { enabled: true } });
      return;
    }

    // Show user move on board
    currentFen = data.fen_after_user;
    ground.set({
      fen: currentFen,
      turnColor: playerColor === "white" ? "black" : "white"
    });
    highlightCheck(data.status_after_user, currentFen);

    // Check if game ended after user move (player wins / stalemate)
    if (data.analysis && data.fen_after_ai === data.fen_after_user) {
      gameOver = true;
      ground.set({ movable: { enabled: false } });
      boardElement.classList.add("board-disabled");
      const winner = determineWinner(data.status);
      setTimeout(() => openAnalysis(data.analysis, winner), 400);
      if (data.history) renderHistory(data.history);
      return;
    }

    // Show AI move after short delay
    if (data.fen_after_ai) {
      setTimeout(() => {
        currentFen = data.fen_after_ai;
        ground.set({ fen: currentFen, turnColor: playerColor });
        highlightCheck(data.status, currentFen);

        // Game ended after AI move?
        if (data.analysis) {
          gameOver = true;
          ground.set({ movable: { enabled: false } });
          boardElement.classList.add("board-disabled");
          const winner = determineWinner(data.status);
          setTimeout(() => openAnalysis(data.analysis, winner), 400);
        }
      }, 600);
    }

    lastLegalMoves = data.legal_moves;
    ground.set({
      movable: {
        enabled: !data.analysis,   // lock if game over
        color: playerColor,
        dests: mapDests(data.legal_moves)
      }
    });

    if (data.history) renderHistory(data.history);
  });
}


// ════════════════════════════════════════════════════════════
//  PROMOTION
// ════════════════════════════════════════════════════════════

function sendPromotionMove(move) {
  ground.set({ movable: { enabled: false } });

  fetch("/move", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ move })
  })
  .then(res => res.json())
  .then(data => {
    currentFen    = data.fen_after_ai;
    lastLegalMoves = data.legal_moves;

    ground.set({
      fen: currentFen,
      turnColor: playerColor,
      movable: {
        enabled: !data.analysis,
        color: playerColor,
        dests: mapDests(data.legal_moves)
      }
    });

    if (data.analysis) {
      gameOver = true;
      boardElement.classList.add("board-disabled");
      const winner = determineWinner(data.status);
      setTimeout(() => openAnalysis(data.analysis, winner), 400);
    }

    if (data.history) renderHistory(data.history);
  });
}

promoButtons.forEach(btn => {
  btn.addEventListener("click", () => {
    if (!pendingPromotionMove) return;
    const piece = btn.dataset.piece;
    const move  = pendingPromotionMove + piece;
    promotionModal.classList.add("hidden");
    pendingPromotionMove = null;
    sendPromotionMove(move);
  });
});

promoCancelBtn.addEventListener("click", () => {
  promotionModal.classList.add("hidden");
  pendingPromotionMove = null;
  ground.set({
    fen: currentFen,
    turnColor: playerColor,
    movable: {
      enabled: true,
      color: playerColor,
      dests: mapDests(lastLegalMoves)
    }
  });
});
