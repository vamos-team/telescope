// Node 22에는 브라우저 저장소(sessionStorage·localStorage)가 없고, Node 25 이상의 localStorage는
// --localstorage-file 없이 undefined나 빈 객체가 된다. 버전마다 다르므로 테스트에서는 항상 메모리 저장소를 쓴다.
class MemoryStorage {
  #m = new Map<string, string>();
  get length() { return this.#m.size; }
  key(i: number) { return [...this.#m.keys()][i] ?? null; }
  getItem(k: string) { return this.#m.get(k) ?? null; }
  setItem(k: string, v: string) { this.#m.set(k, String(v)); }
  removeItem(k: string) { this.#m.delete(k); }
  clear() { this.#m.clear(); }
}

for (const name of ["sessionStorage", "localStorage"] as const) {
  Object.defineProperty(globalThis, name, { value: new MemoryStorage(), configurable: true, writable: true });
}
