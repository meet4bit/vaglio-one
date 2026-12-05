/** Błąd API z kodem tłumaczonym w `errors.*` (np. sod02_author_cannot_approve). Bez zależności od Firebase. */
export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    public params: Record<string, unknown> = {},
  ) {
    super(code)
  }
}
