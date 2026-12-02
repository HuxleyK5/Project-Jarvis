import HomePage from './pages/HomePage';
import AccessGate from './components/AccessGate';

export default function App() {
  return <AccessGate><HomePage /></AccessGate>;
}
