import { createBrowserRouter, RouterProvider, Outlet } from 'react-router';
import { GeniePage } from './pages/genie/GeniePage';

function Layout() {
  return (
    <div className="min-h-screen flex flex-col bg-[#F9F7F4]">
      <header
        className="flex items-center gap-3 px-6 py-3 border-b shrink-0"
        style={{ backgroundColor: '#0B2026' }}
      >
        <div
          className="h-7 w-7 rounded-md flex items-center justify-center shrink-0"
          style={{ backgroundColor: '#FF3621' }}
        >
          <svg viewBox="0 0 20 20" fill="white" className="h-4 w-4">
            <path
              fillRule="evenodd"
              d="M18 5v8a2 2 0 01-2 2h-5l-5 4v-4H4a2 2 0 01-2-2V5a2 2 0 012-2h12a2 2 0 012 2zM7 8H5v2h2V8zm2 0h2v2H9V8zm6 0h-2v2h2V8z"
              clipRule="evenodd"
            />
          </svg>
        </div>
        <span className="text-base font-semibold text-white tracking-tight">
          Child Health Genie
        </span>
        <span className="text-xs text-white/40 ml-1 hidden md:block">
          India · NFHS-5 2019–21
        </span>
      </header>

      <main className="flex-1 overflow-auto p-4 md:p-6">
        <Outlet />
      </main>
    </div>
  );
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [{ path: '/', element: <GeniePage /> }],
  },
]);

export default function App() {
  return <RouterProvider router={router} />;
}
