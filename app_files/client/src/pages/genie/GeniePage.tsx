import { GenieChat, Card } from '@databricks/appkit-ui/react';

export function GeniePage() {
  return (
    <div className="space-y-6 w-full max-w-5xl mx-auto py-4">
      <div className="flex items-start gap-3">
        <div
          className="h-10 w-10 rounded-md flex items-center justify-center shrink-0"
          style={{ backgroundColor: '#FF3621' }}
        >
          <svg viewBox="0 0 20 20" fill="white" className="h-5 w-5">
            <path
              fillRule="evenodd"
              d="M18 5v8a2 2 0 01-2 2h-5l-5 4v-4H4a2 2 0 01-2-2V5a2 2 0 012-2h12a2 2 0 012 2zM7 8H5v2h2V8zm2 0h2v2H9V8zm6 0h-2v2h2V8z"
              clipRule="evenodd"
            />
          </svg>
        </div>
        <div>
          <h1 className="text-2xl font-bold text-[#0B2026]">
            Child Health and Vaccination Analysis
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            Ask plain-English questions about NFHS-5 district indicators, facility coverage,
            and child health need scores. Powered by Databricks AI/BI Genie.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
        {[
          'Which 10 districts have the highest child health need score?',
          'Average vaccination coverage by state, ranked low to high',
          'How many high-capability facilities exist in high-need states?',
        ].map((q) => (
          <Card
            key={q}
            className="p-3 text-sm text-muted-foreground hover:bg-[#F9F7F4] transition-colors cursor-default"
          >
            {q}
          </Card>
        ))}
      </div>

      <Card className="h-[min(640px,72vh)] overflow-hidden p-0">
        <GenieChat
          alias="child-health"
          basePath="/api/genie-sp"
          placeholder="Ask about child health, vaccination, facilities…"
          className="h-full"
        />
      </Card>
    </div>
  );
}
