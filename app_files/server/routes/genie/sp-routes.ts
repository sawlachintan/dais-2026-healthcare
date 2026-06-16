import type { Application, Request, Response } from 'express';

interface GenieEvent {
  type: string;
  [k: string]: unknown;
}

interface AppKitWithGenie {
  genie: {
    sendMessage: (
      alias: string,
      content: string,
      conversationId?: string,
      options?: { signal?: AbortSignal; timeout?: number },
    ) => AsyncIterable<GenieEvent>;
  };
  server: {
    extend(fn: (app: Application) => void): void;
  };
}

function startSse(res: Response): AbortController {
  res.setHeader('Content-Type', 'text/event-stream');
  res.setHeader('Cache-Control', 'no-cache, no-transform');
  res.setHeader('Connection', 'keep-alive');
  res.setHeader('X-Accel-Buffering', 'no');
  res.flushHeaders?.();
  const controller = new AbortController();
  res.on('close', () => controller.abort());
  return controller;
}

function writeSse(res: Response, event: GenieEvent) {
  res.write(`event: ${event.type}\n`);
  res.write(`data: ${JSON.stringify(event)}\n\n`);
}

export function setupGenieSpRoutes(appkit: AppKitWithGenie) {
  appkit.server.extend((app) => {
    app.post('/api/genie-sp/:alias/messages', async (req: Request, res: Response) => {
      const alias = String(req.params.alias);
      const { content, conversationId } = (req.body ?? {}) as {
        content?: string;
        conversationId?: string;
      };
      if (!content || typeof content !== 'string') {
        res.status(400).json({ error: 'content is required' });
        return;
      }

      const controller = startSse(res);
      try {
        for await (const event of appkit.genie.sendMessage(alias, content, conversationId, {
          signal: controller.signal,
        })) {
          writeSse(res, event);
        }
      } catch (err) {
        const message = err instanceof Error ? err.message : String(err);
        console.error('[genie-sp] stream error:', message);
        writeSse(res, { type: 'error', message });
      } finally {
        res.end();
      }
    });
  });
}
