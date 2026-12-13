" ansi.vim - browse and edit ANSI-colored text.
"
" Escape sequences are concealed as markers. :AnsiRaw (F2) shows the
" sequences for editing, :AnsiClean (F3) hides every marker, and
" :AnsiPretty (F4) returns to the marker view.
if exists('g:loaded_ansi_vim')
  finish
endif
let g:loaded_ansi_vim = 1

syntax match ansiColor /\e\[[0-9;]*38;2;[0-9;]*m/ conceal cchar=▮
syntax match ansiReset /\e\[0m/ conceal cchar=·
highlight Conceal guifg=#585b70 ctermfg=240

command! AnsiPretty setlocal conceallevel=2
command! AnsiRaw setlocal conceallevel=0
command! AnsiClean setlocal conceallevel=3
command! AnsiToggle
      \ let &l:conceallevel = &l:conceallevel == 2 ? 0 :
      \ &l:conceallevel == 0 ? 3 : 2

nnoremap <silent> <F2> :AnsiRaw<CR>
nnoremap <silent> <F3> :AnsiClean<CR>
nnoremap <silent> <F4> :AnsiPretty<CR>
