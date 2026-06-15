import { createApp, lakebase, genie, server } from '@databricks/appkit';
import { setupIndiaHeatmapRoutes } from './routes/lakebase/india-heatmap-routes';

createApp({
  plugins: [
    lakebase(),
    genie({
      spaces: {
        'child-health': process.env.DATABRICKS_GENIE_SPACE_ID ?? '01f168fb512e1c8fbba41489632f1d50',
      },
    }),
    server(),
  ],
  onPluginsReady(appkit) {
    setupIndiaHeatmapRoutes(appkit);
  },
}).catch(console.error);
