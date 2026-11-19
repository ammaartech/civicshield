// Direction-aware pill fill (after zel's header pills): an accent-coloured disc grows from
// where the pointer enters a .pill and drains back toward where it leaves.
// One delegated listener pair for the whole page; CSS does the animation.

function place(el, event) {
  const r = el.getBoundingClientRect();
  el.style.setProperty("--fx", `${event.clientX - r.left}px`);
  el.style.setProperty("--fy", `${event.clientY - r.top}px`);
}

export function installPillFill() {
  document.addEventListener("pointerover", (e) => {
    const pill = e.target.closest?.(".pill");
    if (pill && !pill.contains(e.relatedTarget)) place(pill, e);
  });
  document.addEventListener("pointerout", (e) => {
    const pill = e.target.closest?.(".pill");
    if (pill && !pill.contains(e.relatedTarget)) place(pill, e);
  });
}
