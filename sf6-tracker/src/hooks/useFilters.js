import { useState, useMemo } from 'react';

function compareRows(a, b, key, direction) {
  if (key === "mr") {
    const aVal = a.hasMR ? a.mr : (a.lp || 0);
    const bVal = b.hasMR ? b.mr : (b.lp || 0);
    if (a.hasMR === b.hasMR) {
      return (aVal - bVal) * direction;
    }
    if (direction > 0) {
      return a.hasMR ? 1 : -1;
    } else {
      return a.hasMR ? -1 : 1;
    }
  }
  if (key === "rank") return 0;
  if (key === "platform") return ((a.platform || "").localeCompare(b.platform || "")) * direction;
  if (key === "customName") {
    // Sort by custom name if available, otherwise by CFN username
    const aName = a.customName || a.cfnUsername;
    const bName = b.customName || b.cfnUsername;
    return aName.localeCompare(bName) * direction;
  }
  if (key === "sourcePhase") {
    return (a.sourcePhase || "").localeCompare(b.sourcePhase || "", undefined, { numeric: true }) * direction;
  }
  return a[key].localeCompare(b[key]) * direction;
}

export function useFilters(allRows) {
  // { key, direction } of the last column header clicked, or null for the default order
  const [sortConfig, setSortConfig] = useState(null);
  const [currentCharacterFilter, setCurrentCharacterFilter] = useState(null);
  const [mainsOnly, setMainsOnly] = useState(false);
  const [searchTerm, setSearchTerm] = useState('');

  // Apply filters, then the chosen sort
  const filteredRows = useMemo(() => {
    let filtered = [...allRows];

    if (mainsOnly) {
      const playerMainMap = new Map();
      filtered.forEach(row => {
        // Use custom name if available, otherwise CFN username
        const playerKey = row.customName || row.cfnUsername;
        const existing = playerMainMap.get(playerKey);
        if (!existing) {
          playerMainMap.set(playerKey, row);
        } else {
          const existingValue = existing.hasMR ? existing.mr : existing.lp;
          const currentValue = row.hasMR ? row.mr : row.lp;
          if (existing.hasMR === row.hasMR) {
            if (currentValue > existingValue) {
              playerMainMap.set(playerKey, row);
            }
          } else if (row.hasMR) {
            playerMainMap.set(playerKey, row);
          }
        }
      });
      filtered = Array.from(playerMainMap.values());
    }

    if (currentCharacterFilter) {
      filtered = filtered.filter(r => r.character === currentCharacterFilter);
    }

    if (searchTerm) {
      const search = searchTerm.toLowerCase();
      filtered = filtered.filter(r => {
        // Search in custom name, CFN username, and player ID
        const customNameMatch = r.customName && r.customName.toLowerCase().includes(search);
        const cfnUsernameMatch = r.cfnUsername.toLowerCase().includes(search);
        const playerIdMatch = r.playerId.includes(search);
        return customNameMatch || cfnUsernameMatch || playerIdMatch;
      });
    }

    if (sortConfig) {
      filtered.sort((a, b) => compareRows(a, b, sortConfig.key, sortConfig.direction));
    }

    return filtered;
  }, [allRows, mainsOnly, currentCharacterFilter, searchTerm, sortConfig]);

  return {
    filteredRows,
    setSortConfig,
    currentCharacterFilter,
    setCurrentCharacterFilter,
    mainsOnly,
    setMainsOnly,
    searchTerm,
    setSearchTerm
  };
}
