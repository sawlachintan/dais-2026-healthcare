import { createApp, lakebase, server } from '@databricks/appkit';
import { setupIndiaHeatmapRoutes } from './routes/lakebase/india-heatmap-routes';

createApp({
  plugins: [
    lakebase(),
    server(),
  ],
  onPluginsReady(appkit) {
    setupIndiaHeatmapRoutes(appkit);
  },
}).catch(console.error);
