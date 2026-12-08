/* Public xterm IBuffer/IBufferCell API; no DOM screenshot or private renderer access.
 * https://github.com/xtermjs/xterm.js/blob/6.0.0/typings/xterm.d.ts
 */
const LINEAR = Float64Array.from({length: 256}, (_, value) => {
  const normalized = value / 255;
  return normalized <= .04045 ? normalized / 12.92 : ((normalized + .055) / 1.055) ** 2.4;
});
const ANSI_NAMES = ['black', 'red', 'green', 'yellow', 'blue', 'magenta', 'cyan', 'white',
  'brightBlack', 'brightRed', 'brightGreen', 'brightYellow', 'brightBlue', 'brightMagenta', 'brightCyan', 'brightWhite'];
// xterm 6.0.0's default Tango palette (src/browser/Types.ts).
const ANSI_DEFAULT = [0x2e3436, 0xcc0000, 0x4e9a06, 0xc4a000, 0x3465a4, 0x75507b, 0x06989a, 0xd3d7cf,
  0x555753, 0xef2929, 0x8ae234, 0xfce94f, 0x729fcf, 0xad7fa8, 0x34e2e2, 0xeeeeec];
const CUBE = [0, 95, 135, 175, 215, 255];

export function linearToSrgb(value) {
  const normalized = Math.max(0, Math.min(1, value));
  return Math.round(255 * (normalized <= .0031308 ? 12.92 * normalized : 1.055 * normalized ** (1 / 2.4) - .055));
}

export function linearBlendByte(previous, next, alpha) {
  return linearToSrgb(LINEAR[previous] * (1 - alpha) + LINEAR[next] * alpha);
}

function hexColor(value) {
  if (typeof value !== 'string') return null;
  if (/^#[a-f\d]{6}$/i.test(value)) return parseInt(value.slice(1), 16);
  if (/^#[a-f\d]{3}$/i.test(value)) return parseInt([...value.slice(1)].map(char => char + char).join(''), 16);
  return null;
}

export function ansiPalette(theme = {}) {
  theme = theme && typeof theme === 'object' ? theme : {};
  const colors = Array.from({length: 256}, (_, index) => {
    if (index < 16) return hexColor(theme[ANSI_NAMES[index]]) ?? ANSI_DEFAULT[index];
    const override = hexColor(theme.extendedAnsi?.[index - 16]);
    if (override !== null) return override;
    if (index >= 232) {
      const gray = 8 + 10 * (index - 232);
      return (gray << 16) | (gray << 8) | gray;
    }
    const cube = index - 16;
    return (CUBE[Math.floor(cube / 36)] << 16) | (CUBE[Math.floor(cube % 36 / 6)] << 8) | CUBE[cube % 6];
  });
  return colors;
}

export function backgroundRgb(cell, palette = null) {
  if (!cell) return null;
  const code = cell.getBgColor?.();
  if (!Number.isInteger(code) || code < 0) return null;
  const mode = cell.getBgColorMode?.();
  const rgb = typeof cell.isBgRGB === 'function' ? cell.isBgRGB() : mode === 0x3000000;
  if (rgb) return code <= 0xffffff ? code : null;
  const indexed = typeof cell.isBgPalette === 'function' ? cell.isBgPalette() : mode === 0x1000000 || mode === 0x2000000;
  if (!indexed || code > 255) return null;
  if (palette) return Number.isInteger(palette[code]) && palette[code] >= 0 && palette[code] <= 0xffffff ? palette[code] : null;
  if (code < 16) return ANSI_DEFAULT[code];
  if (code >= 232) {
    const gray = 8 + 10 * (code - 232);
    return (gray << 16) | (gray << 8) | gray;
  }
  const cube = code - 16;
  return (CUBE[Math.floor(cube / 36)] << 16) | (CUBE[Math.floor(cube % 36 / 6)] << 8) | CUBE[cube % 6];
}

function axisSamples(extent, count, filtered) {
  const taps = filtered ? Math.min(4, Math.max(1, Math.ceil(extent / count))) : 1;
  return Array.from({length: count}, (_, index) => Array.from({length: taps}, (_, tap) =>
    Math.min(extent - 1, Math.floor((index + (tap + .5) / taps) * extent / count))));
}

export function sampleTerminalGrid(terminal, width, height, {filtered = false} = {}) {
  if (!Number.isInteger(width) || width < 1 || width > 320 || !Number.isInteger(height) || height < 1 || height > 240) {
    throw new RangeError('terminal sample dimensions');
  }
  const columns = terminal?.cols, rows = terminal?.rows, buffer = terminal?.buffer?.active;
  if (!buffer || !Number.isInteger(columns) || columns < 1 || !Number.isInteger(rows) || rows < 1) return null;
  const palette = ansiPalette(terminal.options?.theme);
  const rgb = new Uint8Array(width * height * 3);
  const xs = axisSamples(columns, width, filtered), ys = axisSamples(rows, height, filtered);
  const reusable = buffer.getNullCell?.();
  let validPixels = 0, inspectedCells = 0;
  for (let y = 0; y < height; y++) {
    const lines = ys[y].map(row => buffer.getLine(buffer.viewportY + row));
    for (let x = 0; x < width; x++) {
      let red = 0, green = 0, blue = 0, count = 0, first = null;
      for (const line of lines) for (const column of xs[x]) {
        inspectedCells++;
        const color = backgroundRgb(line?.getCell(column, reusable), palette);
        // Resizing can leave a partially reflowed buffer before the next plasma
        // frame. Never fill missing cells with black or average a partial tap set.
        if (color === null) return null;
        first = color;
        red += LINEAR[(color >>> 16) & 255];
        green += LINEAR[(color >>> 8) & 255];
        blue += LINEAR[color & 255];
        count++;
      }
      if (!count) continue;
      validPixels++;
      const index = (y * width + x) * 3;
      rgb[index] = count === 1 ? (first >>> 16) & 255 : linearToSrgb(red / count);
      rgb[index + 1] = count === 1 ? (first >>> 8) & 255 : linearToSrgb(green / count);
      rgb[index + 2] = count === 1 ? first & 255 : linearToSrgb(blue / count);
    }
  }
  // Default/blank cells are not evidence that the plasma has actually rendered.
  return validPixels === width * height ? {width, height, rgb, validPixels, inspectedCells} : null;
}
