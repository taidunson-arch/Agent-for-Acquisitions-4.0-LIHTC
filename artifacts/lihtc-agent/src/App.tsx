import {setBaseUrl} from "@workspace/api-client-react";
import {apiBase,appBase,demoBase,inDemo} from "@/lib/portfolio-mode";
import {DemoReady} from "@/components/demo-mode";
import { ClerkProvider, Show, SignIn, SignUp, useClerk } from "@clerk/react";
import { publishableKeyFromHost } from "@clerk/react/internal";
import { shadcn } from "@clerk/themes";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Fragment, useEffect, useRef } from "react";
import { Redirect, Route, Switch, Router as WouterRouter, useLocation } from "wouter";
import { FrontDoor } from "@/access/FrontDoor";
import { Gate } from "@/access/Gate";
import Committee from "@/pages/committee";
import Team from "@/pages/team";
import { ErrorBoundary } from "@/components/error-boundary";
import { Shell } from "@/components/shell";
import { Toaster } from "@/components/ui/toaster";
import BuyBoxes from "@/pages/buy-boxes";
import Compare from "@/pages/compare";
import Concentration from "@/pages/concentration";
import Guide from "@/pages/guide";
import Dashboard from "@/pages/dashboard";
import DealPage from "@/pages/deal";
import Intake from "@/pages/intake";
import NotFound from "@/pages/not-found";
import Pipeline from "@/pages/pipeline";

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false, staleTime: 15_000 } },
});
const basePath = inDemo ? demoBase : appBase;
setBaseUrl(apiBase || null);
const clerkPubKey = publishableKeyFromHost(window.location.hostname, import.meta.env.VITE_CLERK_PUBLISHABLE_KEY);
const clerkProxyUrl = import.meta.env.VITE_CLERK_PROXY_URL;
function stripBase(path: string) {
  return basePath && path.startsWith(basePath) ? path.slice(basePath.length) || "/" : path;
}
const appearance = {
  theme: shadcn,
  cssLayerName: "clerk",
  options: {
    logoPlacement: "inside" as const,
    logoImageUrl: `${window.location.origin}${appBase}/logo.svg`,
    logoLinkUrl: basePath || "/",
  },
  variables: {
    colorPrimary: "#25231f",
    colorForeground: "#201c16",
    colorBackground: "#f8f5ee",
    colorMutedForeground: "#595347",
    colorInput: "#ffffff",
    colorInputForeground: "#171511",
    colorNeutral: "#201c16",
    colorDanger: "#932b14",
    fontFamily: "IBM Plex Sans, sans-serif",
    borderRadius: "2px",
  },
  elements: {
    rootBox: "w-full flex justify-center",
    cardBox: "bg-white w-[440px] max-w-full overflow-hidden",
    card: "!shadow-none !border-0 !bg-transparent !rounded-none",
    footer: "!shadow-none !border-0 !bg-transparent !rounded-none",
    headerTitle: "text-black",
    headerSubtitle: "text-stone-700",
    formFieldLabel: "text-stone-900",
    socialButtonsBlockButtonText: "text-black",
    footerActionLink: "text-stone-950 underline",
    footerActionText: "text-stone-700",
    dividerText: "text-stone-700",
    identityPreviewEditButton: "text-black",
    formFieldSuccessText: "text-green-900",
    alertText: "text-red-900",
    formButtonPrimary: "bg-black text-white",
  },
};

/** Drops cached portfolio data whenever the signed-in account changes. */
function CacheReset() {
  const { addListener } = useClerk();
  const prev = useRef<string | null | undefined>(undefined);
  useEffect(
    () =>
      addListener(({ user }) => {
        const id = user?.id ?? null;
        if (prev.current !== undefined && prev.current !== id) queryClient.clear();
        prev.current = id;
      }),
    [addListener],
  );
  return null;
}

function Workbench() {
  const [location] = useLocation();
  const Ready = inDemo ? DemoReady : Fragment;
  return (
    <>
      <Show when="signed-out">{location === "/" ? <FrontDoor /> : <Redirect to="/" />}</Show>
      <Show when="signed-in">
        <Gate>
        <Shell>
          <ErrorBoundary resetKey={location}>
            <Ready>
            <Switch>
              <Route path="/" component={Dashboard} />
              <Route path="/pipeline" component={Pipeline} />
              <Route path="/deals/:id" component={DealPage} />
              <Route path="/compare" component={Compare} />
              <Route path="/concentration" component={Concentration} />
              <Route path="/buy-boxes" component={BuyBoxes} />
              <Route path="/intake" component={Intake} />
              <Route path="/committee" component={Committee} />
              {!inDemo && <Route path="/team" component={Team} />}
              <Route component={NotFound} />
            </Switch>
            </Ready>
          </ErrorBoundary>
        </Shell>
        </Gate>
      </Show>
    </>
  );
}

function Providers() {
  const [, setLocation] = useLocation();
  return (
    <ClerkProvider
      publishableKey={clerkPubKey}
      proxyUrl={clerkProxyUrl}
      appearance={appearance}
      signInUrl={`${basePath}/sign-in`}
      signUpUrl={`${basePath}/sign-up`}
      localization={{
        signIn: { start: { title: "Portfolio sign-in", subtitle: "Access your LIHTC pipeline." } },
        signUp: { start: { title: "Create your account", subtitle: "Start underwriting tax credit deals." } },
      }}
      routerPush={(to) => setLocation(stripBase(to))}
      routerReplace={(to) => setLocation(stripBase(to), { replace: true })}
    >
      <QueryClientProvider client={queryClient}>
        <CacheReset />
        <Switch>
          <Route path="/sign-in/*?">
            <div className="flex min-h-[100dvh] items-center justify-center px-4">
              <SignIn routing="path" path={`${basePath}/sign-in`} signUpUrl={`${basePath}/sign-up`} />
            </div>
          </Route>
          <Route path="/sign-up/*?">
            <div className="flex min-h-[100dvh] items-center justify-center px-4">
              <SignUp routing="path" path={`${basePath}/sign-up`} signInUrl={`${basePath}/sign-in`} />
            </div>
          </Route>
          <Route component={Workbench} />
        </Switch>
        <Toaster />
      </QueryClientProvider>
    </ClerkProvider>
  );
}

export default function App() {
  return (
    <WouterRouter base={basePath}>
      <Switch><Route path="/guide" component={Guide}/><Route component={Providers}/></Switch>
    </WouterRouter>
  );
}
