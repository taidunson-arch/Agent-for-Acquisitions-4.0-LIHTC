import { Router, type IRouter } from "express";
import { authorize } from "../lib/access";
import committeeRouter from "./committee";
import dealsRouter from "./deals";
import healthRouter from "./health";
import teamRouter from "./team";

const router: IRouter = Router();

router.use(healthRouter);
// Everything below requires an authorized firm member.
router.use(authorize);
router.use(teamRouter);
router.use(committeeRouter);
router.use(dealsRouter);

export default router;
