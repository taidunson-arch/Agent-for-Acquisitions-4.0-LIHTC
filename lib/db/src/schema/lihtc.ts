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
    firm: text("owner").notNull(),
    name: text("name").notNull(),
    stage: text("stage").notNull().default("intake"),
    buyBoxId: text("buy_box_id"),
    /** Deal spec consumed by the LIHTC model builder. */
    spec: jsonb("spec").$type<Json>().notNull(),
    /** Read back from the verified workbook; null until the deal is underwritten. */
    results: jsonb("results").$type<Json>(),
    checklist: jsonb("checklist").$type<ChecklistItem[]>().notNull().default([]),
    review: text("review"),
    // Derived for list reads only. Signing and closing always re-evaluate the full deal.
    caseIndex: jsonb("case_index").$type<{revision:string; blocked:boolean; guard:string}>(),
    createdAt: timestamp("created_at").notNull().defaultNow(),
    updatedAt: timestamp("updated_at").notNull().defaultNow(),
  },
  (t) => [index("lihtc_deals_by_owner").on(t.firm, t.updatedAt)],
);

export const buyBoxesTable = pgTable(
  "lihtc_buy_boxes",
  {
    id: text("id").primaryKey(),
    firm: text("owner").notNull(),
    name: text("name").notNull(),
    minDcr: doublePrecision("min_dcr").notNull(),
    maxDeferredFeePct: doublePrecision("max_deferred_fee_pct").notNull(),
    maxTdcPerUnit: doublePrecision("max_tdc_per_unit").notNull(),
    minLpIrrPct: doublePrecision("min_lp_irr_pct").notNull(),
    isDefault: boolean("is_default").notNull().default(false),
  },
  (t) => [index("lihtc_buy_boxes_by_owner").on(t.firm)],
);

export type DealRow = typeof dealsTable.$inferSelect;
export type BuyBoxRow = typeof buyBoxesTable.$inferSelect;

/** Invitation-only access. A row is created by an administrator, then bound to
 *  the account on its first sign-in with that verified email. */
export const membersTable = pgTable("lihtc_members", {
  id: text("id").primaryKey(),
  firm: text("firm").notNull(),
  email: text("email").notNull().unique(),
  userId: text("user_id").unique(),
  role: text("role").notNull(),
  updatedAt: timestamp("updated_at", { withTimezone: true }).notNull().defaultNow(),
});

export const activityTable = pgTable(
  "lihtc_activity",
  {
    id: text("id").primaryKey(),
    firm: text("firm").notNull(),
    actor: text("actor").notNull(),
    action: text("action").notNull(),
    details: text("details").notNull().default(""),
    at: timestamp("at", { withTimezone: true }).notNull().defaultNow(),
  },
  (t) => [index("lihtc_activity_by_firm").on(t.firm, t.at)],
);

/** Append-only committee register. No route updates or deletes these rows. */
export const signaturesTable = pgTable(
  "lihtc_signatures",
  {
    id: text("id").primaryKey(),
    firm: text("firm").notNull(),
    dealId: text("deal_id")
      .notNull()
      .references(() => dealsTable.id, { onDelete: "restrict" }),
    at: timestamp("at", { withTimezone: true }).notNull().defaultNow(),
    action: text("action").notNull(),
    actor: text("actor").notNull(),
    role: text("role").notNull(),
    note: text("note").notNull(),
    revision: text("revision").notNull(),
    /** The case exactly as submitted. */
    workbookId: text("workbook_id"),
    snapshot: jsonb("snapshot").$type<Json>(),
  },
  (t) => [index("lihtc_signatures_by_deal").on(t.firm, t.dealId, t.at)],
);

/** Immutable checked Excel runs; never join the payload to deal or register lists. */
export const workbooksTable = pgTable(
  "lihtc_workbooks",
  {
    id: text("id").primaryKey(),
    firm: text("firm").notNull(),
    dealId: text("deal_id")
      .notNull()
      .references(() => dealsTable.id, { onDelete: "cascade" }),
    version: text("version").notNull(),
    day: text("day").notNull(),
    inputs: text("inputs").notNull(),
    calculation: text("calculation").notNull(),
    digest: text("digest").notNull(),
    payload: text("payload").notNull(),
    createdAt: timestamp("created_at", { withTimezone: true }).notNull().defaultNow(),
  },
  (t) => [index("lihtc_runs_by_deal").on(t.firm, t.dealId, t.inputs)],
);

// One transaction creates the marker and all four cases. Deleting a practice deal
// does not cause the next visit to unexpectedly restore it.
export const demoPortfoliosTable = pgTable("lihtc_demo_portfolios", {
  firm: text("firm").primaryKey(),
  createdAt: timestamp("created_at", {withTimezone:true}).notNull().defaultNow(),
});
