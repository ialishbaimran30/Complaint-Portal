export function positivePage(value) {
  const page = Number(value);
  return Number.isSafeInteger(page) && page > 0 ? page : 1;
}

export function pageOffset(total, limit, requestedPage) {
  return (Math.min(requestedPage, Math.max(1, Math.ceil(total / limit))) - 1) * limit;
}
