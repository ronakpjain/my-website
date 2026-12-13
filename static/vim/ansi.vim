" ansi.vim - edit ANSI-colored text with live colors.
"
" Files open in the hidden-tag view: escape codes are concealed and the text
" is painted in its colors. :AnsiHex shows the [#hex] tags, :AnsiRaw shows the
" literal escape codes, and :AnsiHide returns to colored text. Colors remain
" visible in every view and refresh while editing.
if exists('g:loaded_ansi_vim')
  finish
endif
let g:loaded_ansi_vim = 1

function! s:Hex(line) abort
  let l = substitute(a:line,
        \ '\e\[1;38;2;\(\d\+\);\(\d\+\);\(\d\+\)m',
        \ '\=printf("[b#%02x%02x%02x]", str2nr(submatch(1)), str2nr(submatch(2)), str2nr(submatch(3)))',
        \ 'g')
  let l = substitute(l,
        \ '\e\[38;2;\(\d\+\);\(\d\+\);\(\d\+\)m',
        \ '\=printf("[#%02x%02x%02x]", str2nr(submatch(1)), str2nr(submatch(2)), str2nr(submatch(3)))',
        \ 'g')
  return substitute(l, '\e\[0m', '[]', 'g')
endfunction

function! s:AnsiCode(bold, hex) abort
  let r = str2nr(a:hex[0:1], 16)
  let g = str2nr(a:hex[2:3], 16)
  let b = str2nr(a:hex[4:5], 16)
  return "\e[" . (a:bold ? "1;" : "") . "38;2;" . r . ";" . g . ";" . b . "m"
endfunction

function! s:Ansi(line) abort
  let l = substitute(a:line, '\[b#\(\x\{6}\)\]',
        \ '\=s:AnsiCode(1, submatch(1))', 'g')
  let l = substitute(l, '\[#\(\x\{6}\)\]',
        \ '\=s:AnsiCode(0, submatch(1))', 'g')
  return substitute(l, '\[\]', "\e[0m", 'g')
endfunction

function! s:TagHighlight() abort
  syntax match ansiTag /\[b\?#\x\{6}\]/
  highlight ansiTag guifg=#6c7086 ctermfg=245
  syntax match ansiResetTag /\[\]/
  highlight ansiResetTag guifg=#585b70 ctermfg=240
endfunction

function! s:Group(hex, colors) abort
  if !has_key(a:colors, a:hex)
    let a:colors[a:hex] = len(a:colors) + 1
    execute 'highlight ansiP' . a:colors[a:hex]
          \ . ' guifg=#' . a:hex . ' ctermfg=NONE'
  endif
  return 'ansiP' . a:colors[a:hex]
endfunction

function! s:SpansTags(colors) abort
  for lnum in range(1, line('$'))
    let line = getline(lnum)
    let pos = 0
    let color = ''
    while 1
      let m = matchstrpos(line, '\[b\?#\x\{6}\]\|\[\]', pos)
      if m[1] < 0
        break
      endif
      if !empty(color) && m[1] > pos
        call matchaddpos(s:Group(color, a:colors),
              \ [[lnum, pos + 1, m[1] - pos]], 10)
      endif
      let token = m[0]
      let color = token == '[]' ? '' : matchstr(token, '\x\{6}')
      let pos = m[2]
    endwhile
    if !empty(color) && pos < len(line)
      call matchaddpos(s:Group(color, a:colors),
            \ [[lnum, pos + 1, len(line) - pos]], 10)
    endif
  endfor
endfunction

function! s:SpansAnsi(colors) abort
  for lnum in range(1, line('$'))
    let line = getline(lnum)
    let pos = 0
    let color = ''
    while 1
      let esc = match(line, '\e\[[0-9;]*m', pos)
      if esc < 0
        if !empty(color) && pos < len(line)
          call matchaddpos(s:Group(color, a:colors),
                \ [[lnum, pos + 1, len(line) - pos]], 10)
        endif
        break
      endif
      if !empty(color) && esc > pos
        call matchaddpos(s:Group(color, a:colors),
              \ [[lnum, pos + 1, esc - pos]], 10)
      endif
      let code = matchstr(line, '\e\[[0-9;]*m', esc)
      let color = code == "\e[0m"
            \ ? ''
            \ : matchstr(code, '38;2;\d\+;\d\+;\d\+')
      if !empty(color)
        let parts = split(color, ';')
        let color = printf('%02x%02x%02x', str2nr(parts[2]),
              \ str2nr(parts[3]), str2nr(parts[4]))
      endif
      let pos = esc + len(code)
    endwhile
  endfor
endfunction

function! s:Spans() abort
  call clearmatches()
  let colors = {}
  if match(getline(1, '$'), '\e\[') >= 0
    call s:SpansAnsi(colors)
  else
    call s:SpansTags(colors)
  endif
endfunction

function! s:Watch() abort
  augroup ansi_color_view
    autocmd! * <buffer>
    execute 'autocmd TextChanged,InsertLeave <buffer> call <SID>Spans()'
  augroup END
endfunction

function! s:Restore(mod) abort
  if !a:mod
    setlocal nomodified
  endif
endfunction

function! s:HideTags() abort
  let mod = &modified
  if match(getline(1, '$'), '\e\[') >= 0
    call setline(1, map(getline(1, '$'), {_, l -> s:Hex(l)}))
  endif
  syntax clear
  syntax match ansiTag /\[b\?#\x\{6}\]/ conceal
  syntax match ansiResetTag /\[\]/ conceal
  setlocal conceallevel=3 concealcursor=nvic
  call s:Watch()
  call s:Spans()
  call s:Restore(mod)
endfunction

function! s:ShowTags() abort
  let mod = &modified
  call setline(1, map(getline(1, '$'), {_, l -> s:Hex(l)}))
  syntax clear
  call s:TagHighlight()
  setlocal conceallevel=0 concealcursor=
  call s:Watch()
  call s:Spans()
  call s:Restore(mod)
endfunction

function! s:ShowRaw() abort
  let mod = &modified
  call setline(1, map(getline(1, '$'), {_, l -> s:Ansi(l)}))
  syntax clear
  syntax match ansiEscape /\e\[[0-9;]*m/
  highlight ansiEscape guifg=#6c7086 ctermfg=245
  setlocal conceallevel=0 concealcursor=
  call s:Watch()
  call s:Spans()
  call s:Restore(mod)
endfunction

function! s:Read() abort
  let file = expand('<afile>')
  if !filereadable(file)
    return
  endif
  call setline(1, map(readfile(file), {_, line -> s:Hex(line)}))
  call s:HideTags()
  setlocal nomodified
endfunction

function! s:Write() abort
  let file = expand('<afile>')
  call writefile(map(getline(1, '$'), {_, line -> s:Ansi(line)}), file)
  setlocal nomodified
endfunction

command! -buffer AnsiRaw call s:ShowRaw()
command! -buffer AnsiHex call s:ShowTags()
command! -buffer AnsiHide call s:HideTags()

nnoremap <silent> <buffer> <F2> :AnsiRaw<CR>
nnoremap <silent> <buffer> <F3> :AnsiHide<CR>
nnoremap <silent> <buffer> <F4> :AnsiHex<CR>

augroup ansi_hex
  autocmd!
  autocmd BufReadCmd *.txt call s:Read()
  autocmd BufWriteCmd *.txt call s:Write()
augroup END
