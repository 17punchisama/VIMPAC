import '@fontsource/roboto/latin-400.css';
import '@fontsource/roboto/latin-500.css';
import '@fontsource/roboto/latin-600.css';
import '@fontsource/roboto/latin-700.css';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import './styles.css';
import './measure/design.css';

createRoot(document.getElementById('root')!).render(<App />);
