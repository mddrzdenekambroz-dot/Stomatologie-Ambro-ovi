import EAN13Reader from '@zxing/library/es2015/core/oned/EAN13Reader.js'
import EAN8Reader from '@zxing/library/es2015/core/oned/EAN8Reader.js'
import BitArray from '@zxing/library/es2015/core/common/BitArray.js'

const readers = [new EAN13Reader(), new EAN8Reader()]

function decode(bits, center, counts) {
  for (let direction = 0; direction < 2; direction++) {
    if (direction) bits.reverse()
    for (const reader of readers) {
      try {
        // ZXing validates the check digit before returning the original string.
        const code = reader.decodeRow(center, bits).getText()
        if (/^(?:\d{8}|\d{13})$/.test(code) && !/^(.)\1+$/.test(code))
          counts.set(code, (counts.get(code) || 0) + 1)
        break
      } catch { /* Wrong symbology, missing guards or bad checksum. */ }
    }
  }
}

// Sample a few lines of the original frame, without rotating the entire image.
// Vertical scans also cover phones that don't apply camera orientation metadata.
function scan(image, vertical, slope, counts, sharpen) {
  const { width, height, data } = image
  const length = vertical ? height : width
  const span = vertical ? width : height
  const line = new Uint8Array(length)
  const sums = new Int32Array(length + 1)
  const bits = new BitArray(sharpen ? length * 2 : length)
  const radius = Math.max(12, Math.round(length / 16))
  for (let n = 1; n < 32; n++) {
    const center = Math.floor(span * n / 32)
    for (let i = 0; i < length; i++) {
      const j = Math.round(center + slope * (i - length / 2))
      const offset = (vertical ? i * width + j : j * width + i) * 4
      line[i] = j < 0 || j >= span ? 255 :
        (data[offset] + 2 * data[offset+1] + data[offset+2]) >> 2
      sums[i+1] = sums[i] + line[i]
    }
    // EAN-8 contains 22 dark bars, so skip flat or low-detail rows early.
    let transitions = 0
    const threshold = sums[length] / length
    let dark = false
    bits.clear()
    for (let i = 0; i < length; i++) {
      if (line[i] < threshold - 8 && !dark) {
        dark = true
        transitions++
      } else if (line[i] > threshold + 8) dark = false
      if (!sharpen && line[i] < threshold) bits.set(i)
    }
    if (transitions < 16) continue
    if (!sharpen) {
      decode(bits, center, counts)
      continue
    }
    // Use local brightness in shadow and interpolate narrow bars at half pixels.
    let last = 0
    for (let i = 0; i < length; i++) {
      const begin = Math.max(0, i - radius)
      const end = Math.min(length, i + radius + 1)
      const average = (sums[end] - sums[begin]) / (end - begin)
      const high = 2 * line[i] - (line[i-2] ?? line[i]) - (line[i+2] ?? line[i])
      const contrast = Math.max(-128, Math.min(127, line[i] + sharpen * high - average))
      if (contrast < 0) bits.set(i * 2)
      if (i && last + contrast < 0) bits.set(i * 2 - 1)
      last = contrast
    }
    decode(bits, center, counts)
  }
}

window.clinicReadEAN = async function (source) {
  const w = source.videoWidth ?? source.naturalWidth ?? source.width
  const h = source.videoHeight ?? source.naturalHeight ?? source.height
  if (!w || !h) return []
  const live = 'videoWidth' in source
  const scale = Math.min(1, (live ? 1440 : 2048) / Math.max(w, h))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(w * scale))
  canvas.height = Math.max(1, Math.round(h * scale))
  const ctx = canvas.getContext('2d', { willReadFrequently: true })
  let image
  try {
    ctx.fillStyle = '#fff'
    ctx.fillRect(0, 0, canvas.width, canvas.height)
    ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
    image = ctx.getImageData(0, 0, canvas.width, canvas.height)
  } finally {
    canvas.width = canvas.height = 0
  }
  // Keep the live view responsive. A still photo gets additional angled passes.
  for (const slope of live ? [0] : [0, 0.4, -0.4, 1, -1]) {
    for (const sharpen of slope ? [0.5] : [0, 0.5, 1]) {
      const counts = new Map()
      scan(image, false, slope, counts, sharpen)
      scan(image, true, slope, counts, sharpen)
      // A single distorted row can pass the checksum by chance.
      const matches = [...counts.keys()].filter(code => counts.get(code) > 1)
      if (matches.length) return matches
    }
  }
  return []
}
