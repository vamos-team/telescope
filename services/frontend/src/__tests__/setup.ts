// Node 22에는 브라우저 저장소(sessionStorage·localStorage)가 없다(Node 25부터 기본 제공).
// 없거나 값이 비어 있을 때(Node 25 이상의 localStorage는 --localstorage-file 없이 undefined) 메모리 저장소로 채워
// Node 버전과 상관없이 테스트가 같게 돈다.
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
  if (globalThis[name] == null) Object.defineProperty(globalThis, name, { value: new MemoryStorage(), configurable: true, writable: true });
}
