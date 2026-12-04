// A rotated text run has no reliable horizontal word box in our selection layer.
// Keep the whole source page in view instead of jumping to a table's bottom edge.
export function pdfScrollTarget(right, page, word = null) {
  const pageTop = right.scrollTop + page.getBoundingClientRect().top - right.getBoundingClientRect().top;
  if (!word || word.dataset.rotated === 'true') return Math.max(0, pageTop - 60);
  return Math.max(0, right.scrollTop + word.getBoundingClientRect().top - right.getBoundingClientRect().top - 160);
}
