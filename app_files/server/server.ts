import { createApp, genie, server } from '@databricks/appkit';
import { setupGenieSpRoutes } from './routes/genie/sp-routes';

createApp({
  plugins: [
    genie({
      spaces: {
        'child-health':
          process.env.DATABRICKS_GENIE_SPACE_ID ?? '01f168fb512e1c8fbba41489632f1d50',
      },
    }),
    server(),
  ],
  onPluginsReady(appkit) {
    setupGenieSpRoutes(appkit);
  },
}).catch(console.error);
