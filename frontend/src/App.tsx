import { useRoute } from "./routes";
import RunListView from "./views/RunListView";
import RunView from "./views/RunView";
import CompareView from "./views/CompareView";

export default function App() {
  const route = useRoute();
  return (
    <div className="app">
      <header className="topbar">
        <a href="#/" className="brand">
          agent run review console
        </a>
        <nav>
          <a href="#/">Runs</a>
          <a href="/docs" target="_blank" rel="noreferrer">
            API
          </a>
        </nav>
      </header>
      <main>
        {route.view === "list" && <RunListView />}
        {route.view === "run" && <RunView id={route.id} initialStep={route.step} />}
        {route.view === "compare" && <CompareView a={route.a} b={route.b} />}
      </main>
    </div>
  );
}
