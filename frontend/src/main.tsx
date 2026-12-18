import { lazy, StrictMode, Suspense, type ReactNode } from 'react';
import { createRoot } from 'react-dom/client';
import { BrowserRouter, Route, Routes, useParams } from 'react-router-dom';
import { Compare, Home, Wishlist } from './catalog';
import { ProductDetail } from './product';
import { BrandShop, CategoryShop, Shop } from './shop';
import { PasswordReset, StaffSignIn } from './auth';
import { Account, OrderDetail, Support } from './customer';
import { Cart, Checkout } from './checkout';
import { StoreProvider, useStore } from './store';
import { Empty, PageTitle, Shell } from './ui';
// Self-hosted fonts: Poppins for Latin text (Latin and Latin Extended only),
// Kantumruy Pro for Khmer (one variable file covers weights 100–700).
import '@fontsource/poppins/latin-400.css';
import '@fontsource/poppins/latin-ext-400.css';
import '@fontsource/poppins/latin-600.css';
import '@fontsource/poppins/latin-ext-600.css';
import '@fontsource/poppins/latin-700.css';
import '@fontsource/poppins/latin-ext-700.css';
import '@fontsource/poppins/latin-800.css';
import '@fontsource/poppins/latin-ext-800.css';
import '@fontsource-variable/kantumruy-pro/wght.css';
import './base.css';
import './storefront.css';
import './premium.css';
import './panels.css';
import './discovery.css';

const POS = lazy(() => import('./pos').then((module) => ({ default: module.POS })));
const Admin = lazy(() => import('./admin').then((module) => ({ default: module.Admin })));
const Receipt = lazy(() => import('./receipt').then((module) => ({ default: module.ReceiptPage })));

function StaffRoute({ children }: { children: ReactNode }) {
  const { tr } = useStore();
  return <Suspense fallback={<section className="wrap page"><p role="status">{tr('Loading workspace…', 'កំពុងផ្ទុកកន្លែងធ្វើការ…')}</p></section>}>
    {children}
  </Suspense>;
}

function ProductRoute() {
  const { slug } = useParams();
  return <ProductDetail key={slug} />;
}

function NotFound() {
  const { tr } = useStore();
  return <section className="wrap page"><PageTitle>{tr('Page not found', 'រកមិនឃើញទំព័រ')}</PageTitle><Empty to="/" action={tr('Go home', 'ទៅទំព័រដើម')}>{tr('This page is unavailable.', 'ទំព័រនេះមិនមានទេ។')}</Empty></section>;
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <StoreProvider>
      <BrowserRouter>
        <Routes>
          <Route element={<Shell />}>
            <Route index element={<Home />} />
            <Route path="shop" element={<Shop />} />
            <Route path="brands/:slug" element={<BrandShop />} />
            <Route path="categories/:slug" element={<CategoryShop />} />
            <Route path="products/:slug" element={<ProductRoute />} />
            <Route path="compare" element={<Compare />} />
            <Route path="wishlist" element={<Wishlist />} />
            <Route path="cart" element={<Cart />} />
            <Route path="checkout" element={<Checkout />} />
            <Route path="account" element={<Account />} />
            <Route path="reset-password" element={<PasswordReset />} />
            <Route path="staff/sign-in" element={<StaffSignIn />} />
            <Route path="orders/:id" element={<OrderDetail />} />
            <Route path="orders/:id/receipt" element={<StaffRoute><Receipt /></StaffRoute>} />
            <Route path="support" element={<Support />} />
            <Route path="pos" element={<StaffRoute><POS /></StaffRoute>} />
            <Route path="admin" element={<StaffRoute><Admin /></StaffRoute>} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </StoreProvider>
  </StrictMode>,
);
