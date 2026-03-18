function hex(value: number) {
  return value.toString(16).padStart(2, '0')
}

export function createLocalId() {
  if (typeof crypto !== 'undefined') {
    if (typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID()
    }

    if (typeof crypto.getRandomValues === 'function') {
      const bytes = crypto.getRandomValues(new Uint8Array(16))
      bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40
      bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80

      return [
        Array.from(bytes.slice(0, 4), hex).join(''),
        Array.from(bytes.slice(4, 6), hex).join(''),
        Array.from(bytes.slice(6, 8), hex).join(''),
        Array.from(bytes.slice(8, 10), hex).join(''),
        Array.from(bytes.slice(10, 16), hex).join(''),
      ].join('-')
    }
  }

  return `${Date.now()}-${Math.random().toString(16).slice(2, 12)}`
}
