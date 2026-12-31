// All positions here are CSS pixels after camera projection.
type Disk = { x: number; y: number; r: number };
type Rect = { left: number; top: number; right: number; bottom: number };

const clamp = (n: number, a: number, b: number) => Math.max(a, Math.min(n, b));

function intersects(rect: Rect, disk: Disk) {
  const dx = disk.x - clamp(disk.x, rect.left, rect.right);
  const dy = disk.y - clamp(disk.y, rect.top, rect.bottom);
  return dx * dx + dy * dy < (disk.r + 3) ** 2;
}

export function placeLabels(
  disks: Disk[], buttons: (HTMLButtonElement | null)[], selected: number,
  width: number, height: number, legendHeight: number,
) {
  const floor = height - legendHeight - 4;
  const occupied: Rect[] = [
    {left: width - 58, right: width, top: height - 177, bottom: height},
  ];
  // Batch reads before writes to avoid a reflow per cluster.
  const sizes = buttons.map(el => el && [el.offsetWidth, el.offsetHeight]);
  const order = disks.map((_, i) => i);
  if (selected > 0) order.unshift(...order.splice(selected, 1));
  for (const i of order) {
    const el = buttons[i], size = sizes[i];
    if (!el || !size) continue;
    const {x, y, r} = disks[i];
    const [w,h] = size;
    const left = clamp(x - w/2, 6, width-w-6);
    let place: Rect | undefined;
    if (r > 0 && x >= 0 && x <= width && y >= 0 && y <= height) {
      // Prefer a centred caption just below the sphere. Try above and
      // beside it before giving up. Avoid ambiguous far-away captions.
      const options = [
        [left, y+r+6], [left, y-r-h-6],
        [x+r+6,y-h/2], [x-r-w-6,y-h/2],
      ];
      for (const shift of [-0.28, 0.28]) {
        const a = clamp(left + shift*w, 6, width-w-6);
        options.push([a, y+r+6],[a,y-r-h-6]);
      }
      for (const [px,py] of options) {
        const l=Math.round(px), t=Math.round(py);
        const box={left:l, top:t, right:l+w, bottom:t+h};
        if(l<5 || l+w>width-5 || t<52 || t+h>floor) continue;
        if(occupied.some(b=>l<b.right+4 && l+w>b.left-4 && t<b.bottom+4 && t+h>b.top-4)) continue;
        if(disks.some(d=>d.r>0 && intersects(box,d))) continue;
        place=box;
        break;
      }
    }
    el.style.visibility = place ? "visible" : "hidden";
    if(place) {
      occupied.push(place);
      el.style.transform = "translate3d("+place.left+"px,"+place.top+"px,0)";
    }
  }
}
