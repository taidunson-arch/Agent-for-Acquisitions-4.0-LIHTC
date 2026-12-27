import { boolean, doublePrecision, index, jsonb, pgTable, text, timestamp } from "drizzle-orm/pg-core";

export type Json = Record<string, unknown>;

export interface ChecklistItem {
  id: string;
  title: string;
  category: string;
  done: boolean;
}

export const dealsTable = pgTable(
  "lihtc_deals",
  {
    id: text("id").primaryKey(),
    owner: text("owner").notNull(),
    name: text("name").notNull(),
    stage: text("stage").notNull().default("intake"),
    buyBoxId: text("buy_box_id"),
    /** Deal spec consumed by the LIHTC model builder. */
    spec: jsonb("spec").$type<Json>().notNull(),
    /** Read back from the verified workbook; null until the deal is underwritten. */
    results: jsonb("results").$type<Json>(),
    checklist: jsonb("checklist").$type<ChecklistItem[]>().notNull().default([]),
    review: text("review"),
    createdAt: timestamp("created_at").notNull().defaultNow(),
    updatedAt: timestamp("updated_at").notNull().defaultNow(),
  },
  (t) => [index("lihtc_deals_by_owner").on(t.owner, t.updatedAt)],
);

export const buyBoxesTable = pgTable(
  "lihtc_buy_boxes",
  {
    id: text("id").primaryKey(),
    owner: text("owner").notNull(),
    name: text("name").notNull(),
    minDcr: doublePrecision("min_dcr").notNull(),
    maxDeferredFeePct: doublePrecision("max_deferred_fee_pct").notNull(),
    maxTdcPerUnit: doublePrecision("max_tdc_per_unit").notNull(),
    minLpIrrPct: doublePrecision("min_lp_irr_pct").notNull(),
    isDefault: boolean("is_default").notNull().default(false),
  },
  (t) => [index("lihtc_buy_boxes_by_owner").on(t.owner)],
);

export type DealRow = typeof dealsTable.$inferSelect;
export type BuyBoxRow = typeof buyBoxesTable.$inferSelect;
