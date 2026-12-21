// The switch of the seat boards on /inside/ (ADR-0063). The page carries both views of every board, the one that opens
// first in front, and the switch hidden: without a script both views read in order. With it, this shows the board's
// default view (data-default), reveals the switch, and swaps the views on a press. Tested in scripts/test_seat_boards.mjs.
export function initSeatBoards(root) {
  root.querySelectorAll('.in-board').forEach((board) => {
    const sw = board.querySelector('.in-board-switch');
    const views = board.querySelectorAll('.in-board-view');
    if (!sw || views.length < 2) return;
    const buttons = sw.querySelectorAll('button');
    const show = (view) => {
      views.forEach((v) => { v.hidden = v.getAttribute('data-view') !== view; });
      buttons.forEach((b) => b.setAttribute('aria-pressed', String(b.getAttribute('data-view') === view)));
    };
    buttons.forEach((b) => b.addEventListener('click', () => show(b.getAttribute('data-view'))));
    sw.hidden = false;
    show(board.getAttribute('data-default') === 'sample' ? 'sample' : 'real');
  });
}

if (typeof document !== 'undefined') initSeatBoards(document);
