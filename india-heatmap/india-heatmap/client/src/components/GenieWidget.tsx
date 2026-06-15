import { useState } from 'react';
import { MessageSquare, X } from 'lucide-react';
import {
  Button,
  GenieChat,
  Sheet,
  SheetContent,
  SheetHeader,
  SheetTitle,
} from '@databricks/appkit-ui/react';

export function GenieWidget() {
  const [open, setOpen] = useState(false);

  return (
    <>
      {/* Floating action button */}
      <Button
        type="button"
        size="lg"
        onClick={() => setOpen(true)}
        className="fixed bottom-6 right-6 z-40 h-14 px-5 rounded-full shadow-lg hover:shadow-xl transition-shadow"
        style={{ backgroundColor: '#FF3621', color: 'white' }}
      >
        <MessageSquare className="mr-2 h-5 w-5" />
        Ask Genie
      </Button>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent
          side="right"
          className="w-full sm:max-w-lg flex flex-col p-0"
        >
          <SheetHeader className="border-b px-5 py-4 flex flex-row items-start justify-between gap-3 space-y-0">
            <div>
              <SheetTitle className="text-base">
                Child Health and Vaccination Analysis
              </SheetTitle>
              <p className="text-xs text-muted-foreground mt-1">
                Ask questions about the underlying health and facility data.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-muted-foreground hover:text-foreground"
              aria-label="Close"
            >
              <X className="h-4 w-4" />
            </button>
          </SheetHeader>
          <div className="flex-1 overflow-hidden">
            <GenieChat
              alias="child-health"
              placeholder="Ask about child health, vaccination, facilities…"
              className="h-full"
            />
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
