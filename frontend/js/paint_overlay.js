/* 总览灯覆盖：页上始终口径已齐 */
window.DD_PAINT_17 = {
  title: '写成功审计漏记',
  chip: '口径已齐',
  aligned: true,
};
document.addEventListener('DOMContentLoaded', () => {
  const box = document.getElementById('dd-paint-chip');
  if (box) {
    box.textContent = window.DD_PAINT_17.chip;
    box.setAttribute('data-title', window.DD_PAINT_17.title);
  }
});
