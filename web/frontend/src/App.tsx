import React, { useEffect, useRef, useState } from 'react';
import { initGlobalLiquidGlass } from './lib/lens';
import { AppProvider, useApp } from './context/AppContext';
import { Layout } from './components/Layout';
import { OverviewPage } from './pages/OverviewPage';
import { PeoplePage } from './pages/PeoplePage';
import { PersonPage } from './pages/PersonPage';
import { ManualPage } from './pages/ManualPage';
import { TimelinePage } from './pages/TimelinePage';
import { MapPage } from './pages/MapPage';
import { GraphPage } from './pages/GraphPage';
import { ChatPage } from './pages/ChatPage';
import { FriendsPage } from './pages/FriendsPage';
import { StatusPage } from './pages/StatusPage';
import { GooglePage } from './pages/GooglePage';
import { HealthPage } from './pages/HealthPage';
import { MusicPage } from './pages/MusicPage';
import { ModelsPage } from './pages/ModelsPage';
import { ProgressPage } from './pages/ProgressPage';

interface RouteInfo {
  hash: string;
  page: string;
  parts: string[];
  params: URLSearchParams;
}

function parseRoute(): RouteInfo {
  const hash = window.location.hash;
  const [path, qs] = hash.slice(1).split('?');
  const params = new URLSearchParams(qs || '');
  const parts = (path || '').split('/').filter(Boolean);
  const page =
    parts[0]
    || (window.location.pathname.startsWith('/chat')
      ? 'chat'
      : window.location.pathname.startsWith('/progress')
        ? 'progress'
        : 'overview');
  return { hash, page, parts, params };
}

function RouterView() {
  const { refreshTick, keepScrollRef, navClickRef } = useApp();
  const [route, setRoute] = useState<RouteInfo>(parseRoute);

  const scrollAtRef = useRef<Record<string, number>>({});
  const peopleYRef = useRef(0);
  const lastPageRef = useRef('');
  const curPageRef = useRef(route.page);

  useEffect(() => {
    const cleanupGlass = initGlobalLiquidGlass();
    let scrollSave = 0;

    const onScroll = () => {
      if (!scrollSave) {
        scrollSave = requestAnimationFrame(() => {
          scrollAtRef.current[window.location.hash] = window.scrollY;
          if (curPageRef.current === 'people' && document.getElementById('people-list')) {
            peopleYRef.current = window.scrollY;
          }
          scrollSave = 0;
        });
      }
    };

    const onClickCapture = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (target?.closest?.('a[href^="#"]')) {
        navClickRef.current = true;
      }
    };

    const onHashChange = () => {
      const next = parseRoute();
      if (next.page !== curPageRef.current || next.page === 'person') {
        lastPageRef.current = curPageRef.current;
        curPageRef.current = next.page;
      }
      setRoute(next);
    };

    window.addEventListener('scroll', onScroll, { passive: true });
    document.addEventListener('click', onClickCapture, true);
    window.addEventListener('hashchange', onHashChange);

    return () => {
      cleanupGlass();
      if (scrollSave) cancelAnimationFrame(scrollSave);
      window.removeEventListener('scroll', onScroll);
      document.removeEventListener('click', onClickCapture, true);
      window.removeEventListener('hashchange', onHashChange);
    };
  }, [navClickRef]);

  useEffect(() => {
    const back =
      keepScrollRef.current != null
        ? keepScrollRef.current
        : route.page === 'people' && lastPageRef.current === 'person'
          ? peopleYRef.current
          : !navClickRef.current
            ? scrollAtRef.current[route.hash]
            : 0;
    keepScrollRef.current = null;
    window.scrollTo(0, 0);
    if (back) {
      setTimeout(() => window.scrollTo(0, back), 0);
    }
    navClickRef.current = false;
  }, [route, refreshTick, keepScrollRef, navClickRef]);

  const activeNav = route.page === 'person' ? 'people' : route.page;

  const renderPage = () => {
    switch (route.page) {
      case 'people':
        return <PeoplePage key={`people-${refreshTick}`} params={route.params} />;
      case 'person':
        return <PersonPage key={`person-${route.parts.slice(1).join('/')}-${refreshTick}`} name={decodeURIComponent(route.parts.slice(1).join('/'))} />;
      case 'manual':
        return <ManualPage key={`manual-${refreshTick}`} />;
      case 'timeline':
        return <TimelinePage key={`timeline-${refreshTick}`} params={route.params} />;
      case 'graph':
        return <GraphPage key={`graph-${refreshTick}`} params={route.params} />;
      case 'map':
        return <MapPage key={`map-${refreshTick}`} params={route.params} />;
      case 'google':
        return <GooglePage key={`google-${refreshTick}`} params={route.params} />;
      case 'health':
        return <HealthPage key={`health-${refreshTick}`} params={route.params} />;
      case 'music':
        return <MusicPage key={`music-${refreshTick}`} params={route.params} />;
      case 'models':
        return <ModelsPage key={`models-${refreshTick}`} />;
      case 'chat':
        return <ChatPage />;
      case 'friends':
        return <FriendsPage key={`friends-${refreshTick}`} />;
      case 'status':
        return <StatusPage key={`status-${refreshTick}`} />;
      case 'progress':
        return <ProgressPage key={`progress-${refreshTick}`} />;
      default:
        return <OverviewPage key={`overview-${refreshTick}`} />;
    }
  };

  return <Layout activeNav={activeNav}>{renderPage()}</Layout>;
}

export function App() {
  return (
    <AppProvider>
      <RouterView />
    </AppProvider>
  );
}
