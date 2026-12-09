import React from 'react';
import ReactDOM from 'react-dom/client';
import '../styles/friend.css';
import { FriendApp } from './FriendApp';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <FriendApp />
  </React.StrictMode>,
);
