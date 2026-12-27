import { clerkMiddleware } from "@clerk/express";
import { publishableKeyFromHost } from "@clerk/shared/keys";
import cors from "cors";
import express, { type Express } from "express";
import pinoHttp from "pino-http";
import { ModelError } from "./lib/worker";
import { SpecError } from "./lib/engine";
import { logger } from "./lib/logger";
import {
  CLERK_PROXY_PATH,
  clerkProxyMiddleware,
  getClerkProxyHost,
} from "./middlewares/clerkProxyMiddleware";
import router from "./routes";

const app: Express = express();

app.use(
  pinoHttp({
    logger,
    serializers: {
      req(req) {
        return { id: req.id, method: req.method, url: req.url?.split("?")[0] };
      },
      res(res) {
        return { statusCode: res.statusCode };
      },
    },
  }),
);
app.use(CLERK_PROXY_PATH, clerkProxyMiddleware());
// The web app is same-origin, so no cross-origin access is granted.
app.use(cors({ origin: false }));
app.use(express.json({ limit: "8mb" }));
app.use(
  "/api",
  clerkMiddleware((req) => ({
    publishableKey: publishableKeyFromHost(
      getClerkProxyHost(req) ?? "",
      process.env.CLERK_PUBLISHABLE_KEY,
    ),
  })),
);
app.use("/api", router);

app.use(
  (err: unknown, req: express.Request, res: express.Response, _next: express.NextFunction) => {
    if (err && typeof err === "object" && "type" in err && err.type === "entity.too.large") {
      res.status(413).json({ error: "Request body exceeds the 8 MiB limit." });
      return;
    }
    if (err instanceof ModelError) {
      if(err.status===503)res.set("Retry-After","15");
      res.status(err.status).json({error:err.message});return;
    }
    if (err instanceof SpecError) {
      res.status(422).json({ error: err.message });
      return;
    }
    req.log.error({ err }, "Unhandled API error");
    res.status(500).json({ error: "Unable to complete this request." });
  },
);

export default app;
