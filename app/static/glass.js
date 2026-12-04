// Liquid glass: bends what is behind an element near its edges. Only Chromium can do this to a backdrop.
// Other browsers keep the plain blur set in style.css.
const NS = "http://www.w3.org/2000/svg";
const supported = navigator.userAgentData?.brands.some((b) => b.brand === "Chromium");

export function liquidGlass(element, { edge = 18, bend = 60, blur = 2 } = {}) {
  if (!supported) return;
  const id = `glass-${element.id}`;
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "filters");
  svg.setAttribute("aria-hidden", "true");
  document.body.append(svg);

  new ResizeObserver(() => {
    const w = element.offsetWidth, h = element.offsetHeight, r = parseFloat(getComputedStyle(element).borderTopLeftRadius);
    if (!w || !h) return;
    // Red pushes sideways and blue pushes up and down. The grey middle leaves the backdrop alone.
    const map = `<svg xmlns="${NS}" width="${w}" height="${h}"><defs>
      <linearGradient id="x"><stop stop-color="#000"/><stop offset="1" stop-color="#f00"/></linearGradient>
      <linearGradient id="y" x2="0" y2="1"><stop stop-color="#000"/><stop offset="1" stop-color="#00f"/></linearGradient></defs>
      <rect width="${w}" height="${h}" fill="url(#x)"/><rect width="${w}" height="${h}" fill="url(#y)" style="mix-blend-mode:screen"/>
      <rect x="${edge}" y="${edge}" width="${w - 2 * edge}" height="${h - 2 * edge}" rx="${Math.max(0, Math.min(r, h / 2) - edge / 2)}" fill="#800080" style="filter:blur(${edge / 2}px)"/></svg>`;
    svg.innerHTML = `<filter id="${id}" x="0" y="0" width="${w}" height="${h}" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB">
      <feImage href="data:image/svg+xml,${encodeURIComponent(map)}" width="${w}" height="${h}" result="map"/>
      <feDisplacementMap in="SourceGraphic" in2="map" scale="${-bend}" xChannelSelector="R" yChannelSelector="B"/>
      <feGaussianBlur stdDeviation="${blur}"/></filter>`;
    element.style.backdropFilter = `url(#${id}) saturate(1.5)`;
  }).observe(element);
}
