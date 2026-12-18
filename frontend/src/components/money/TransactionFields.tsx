import type { CategorySource, MoneyCategory, TransactionType } from "../../module-types";

export const CATEGORIES: MoneyCategory[] = ["Food", "Transport", "Shopping", "Bills", "Health", "Education", "Entertainment", "Housing", "Salary", "Transfer", "Other"];
const SOURCES: Record<Exclude<CategorySource, "user">, string> = { rule: "your rule", word: "known word", ai: "AI suggestion" };

/** Says where a category came from, unless the owner chose it. A percentage would look more exact than it is. */
export function categoryOrigin(category: string, source: CategorySource | null): string {
  if (source === "user") return category;
  return source ? `${category} (${SOURCES[source]})` : category === "Other" ? "Other (unsure)" : category;
}

export type TransactionValues = { transaction_date: string; description: string; amount: string; transaction_type: TransactionType; category: MoneyCategory };

export const valuesOf = ({ transaction_date, description, amount, transaction_type, category }: TransactionValues): TransactionValues =>
  ({ transaction_date, description, amount, transaction_type, category });
export const sameValues = (one: TransactionValues, other: TransactionValues) =>
  Number(one.amount) === Number(other.amount) && (["transaction_date", "description", "transaction_type", "category"] as const).every((name) => one[name] === other[name]);

export function TransactionFields({ values, onChange }: { values: TransactionValues; onChange: (values: TransactionValues) => void }) {
  const set = (change: Partial<TransactionValues>) => onChange({ ...values, ...change });
  return <>
    <label><span>Date</span><input type="date" required value={values.transaction_date} onChange={(event) => set({ transaction_date: event.target.value })}/></label>
    <label><span>Description</span><input required minLength={2} maxLength={500} value={values.description} onChange={(event) => set({ description: event.target.value })}/></label>
    <label><span>Amount</span><input type="number" required min="0.01" step="0.01" value={values.amount} onChange={(event) => set({ amount: event.target.value })}/></label>
    <label><span>Type</span><select value={values.transaction_type} onChange={(event) => set({ transaction_type: event.target.value as TransactionType })}><option value="expense">Money out</option><option value="income">Money in</option></select></label>
    <label><span>Category</span><select value={values.category} onChange={(event) => set({ category: event.target.value as MoneyCategory })}>{CATEGORIES.map((name) => <option key={name}>{name}</option>)}</select></label>
  </>;
}
