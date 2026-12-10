import { useState } from 'react';
import './styles.css';
import Header from './components/Header';
import FilterControls from './components/FilterControls';
import SearchBox from './components/SearchBox';
import PlayerTable from './components/PlayerTable';
import StatsTab from './components/StatsTab';
import ScrollToTop from './components/ScrollToTop';
import { usePlayerData } from './hooks/usePlayerData';
import { useFilters } from './hooks/useFilters';

function App() {
  const [sortDirection, setSortDirection] = useState(1);
  const [activeTab, setActiveTab] = useState('table');

  // Custom hooks for data and filtering
  const { allRows, lastUpdated, totalPlayers, currentMode, setCurrentMode, phaseList, currentPhase, setCurrentPhase, isPeakPhaseView } = usePlayerData();
  const {
    filteredRows,
    setSortConfig,
    currentCharacterFilter,
    setCurrentCharacterFilter,
    mainsOnly,
    setMainsOnly,
    searchTerm,
    setSearchTerm
  } = useFilters(allRows);

  // Get unique characters for dropdown
  const characters = [...new Set(allRows.map(row => row.character))].sort();

  const handleCharacterImageClick = (character) => {
    setCurrentCharacterFilter(character);
  };

  const handleSort = (key) => {
    const newDirection = sortDirection * -1;
    setSortDirection(newDirection);
    
    setSortConfig({ key, direction: newDirection });
  };

  return (
    <div className="container-fluid py-4">
      <Header lastUpdated={lastUpdated} totalPlayers={totalPlayers} />

      <FilterControls
        currentMode={currentMode}
        setCurrentMode={setCurrentMode}
        currentCharacterFilter={currentCharacterFilter}
        setCurrentCharacterFilter={setCurrentCharacterFilter}
        characters={characters}
        mainsOnly={mainsOnly}
        setMainsOnly={setMainsOnly}
        phaseList={phaseList}
        setCurrentPhase={setCurrentPhase}
        currentPhase={currentPhase}
      />
      {!isPeakPhaseView && parseInt(currentPhase.replace("Phase ", ""), 10) < 11 ? <div className='player-id unavailable'>*Highest MR data unavailable pre-Phase 11</div> : <></>}

      <SearchBox searchTerm={searchTerm} setSearchTerm={setSearchTerm} />

      {/* Tab Navigation */}
      <div className="tab-navigation">
        <button
          className={`tab-button ${activeTab === 'table' ? 'active' : ''}`}
          onClick={() => {
            setActiveTab('table');
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }}
        >
          <i className="bi bi-table"></i> Player Table
        </button>
        <button
          className={`tab-button ${activeTab === 'stats' ? 'active' : ''}`}
          onClick={() => {
            setActiveTab('stats');
            window.scrollTo({ top: 0, behavior: 'smooth' });
          }}
        >
          <i className="bi bi-bar-chart-fill"></i> Statistics
        </button>
      </div>

      {/* Conditional Rendering Based on Active Tab */}
      {activeTab === 'table' ? (
        <PlayerTable
          filteredRows={filteredRows}
          handleCharacterImageClick={handleCharacterImageClick}
          handleSort={handleSort}
          setSearchTerm={setSearchTerm}
          isPeakPhaseView={isPeakPhaseView}
        />
      ) : (
        <StatsTab filteredRows={filteredRows} />
      )}

      <footer className="footer mt-5">
        <div className="footer-content">
          <p className="footer-text footer-community">
            <span className="footer-community-name">Louisiana FGC Community</span>
          </p>
          <div className="footer-links">
            <a href="https://discord.gg/MeXsRzt5R" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="LAFGC Discord">
              <i className="bi bi-discord"></i>
            </a>
            <a href="https://x.com/LAFGCTV" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="LAFGC X (Twitter)">
              <i className="bi bi-twitter-x"></i>
            </a>
            <a href="https://youtube.com/@lafgctv2096" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="LAFGC YouTube">
              <i className="bi bi-youtube"></i>
            </a>
          </div>
          
          <div className="footer-divider"></div>
          
          <p className="footer-text">
            Issues? Contact <span className="footer-handle">@FroggyAirplane</span>
          </p>
          <div className="footer-links">
            <a href="https://discord.com/users/FroggyAirplane" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="Discord">
              <i className="bi bi-discord"></i>
            </a>
            <a href="https://x.com/FroggyAirplane" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="X (Twitter)">
              <i className="bi bi-twitter-x"></i>
            </a>
            <a href="https://youtube.com/@froggyairplane" target="_blank" rel="noopener noreferrer" className="footer-link" aria-label="LAFGC YouTube">
              <i className="bi bi-youtube"></i>
            </a>
          </div>
        </div>
      </footer>

      <ScrollToTop />
    </div>
  );
}

export default App;
