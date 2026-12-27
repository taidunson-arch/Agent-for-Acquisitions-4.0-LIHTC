import { Router, type IRouter } from "express";
import { authorization, principal } from "../lib/access";
import { initializeDemo } from "../lib/demo-portfolio";
import committeeRouter from "./committee";
import dealsRouter from "./deals";
import healthRouter from "./health";
import teamRouter from "./team";

const router: IRouter = Router();
router.use(healthRouter);

// A separate authenticated mount scopes even raw downloads and streaming calls.
// Team and membership routes never run against the demo namespace.
router.post("/demo/start", authorization("initialize"), async (_req, res) => {
  await initializeDemo(principal(res).firm);
  res.json({ ready: true });
});
const practice = Router();
practice.use(authorization("demo"));
practice.get("/access", (_req, res) => {
  const { email, firm, role } = principal(res);
  res.json({ email, firm, role });
});
practice.use(committeeRouter, dealsRouter);
practice.use((_req, res) => {
  res.status(404).json({ error: "Not available in Demo Mode." });
});
router.use("/demo/api", practice);
router.use(authorization("live"));
router.use(teamRouter);
router.use(committeeRouter);
router.use(dealsRouter);

export default router;
