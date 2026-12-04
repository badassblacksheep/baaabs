// Private slots of the pinned model-viewer build.
export function slot(object, name) {
  for (let prototype = object; prototype; prototype = Object.getPrototypeOf(prototype)) {
    const symbol = Object.getOwnPropertySymbols(prototype).find(key => key.description === name);
    if (symbol) return object[symbol];
  }
}
